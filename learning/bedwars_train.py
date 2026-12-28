"""Standalone sampled PPO for the unenchanted flat-ground Bedwars action space."""

import argparse
from collections import Counter, defaultdict
import json
from math import isfinite
import os
from pathlib import Path
from random import Random
import signal
from statistics import mean
import subprocess
from time import monotonic

from learning.bedwars_space import ACTION_NAMES, OBSERVATION_SIZE, SCHEMA, BedwarsFeatures, decode, head_sizes
from learning.engagement_benchmark import DISTANCES, HASHES, MOTION, RETENTION, frozen_weights, rival_for
from learning.feedforward_train import Budget, Stopped, event, launch_worker, show_progress, show_status, write_json
from learning.pilot_env import LoadoutOptions, scenario
from physics.damage import Weapon
from physics.duel import TargetingYaw
from physics.equipment import BEDWARS_ARMOR

MODULE = "learning.bedwars_train"
WEIGHTS = Path("out/engagement-baselines")
COMPARISON_SECONDS, LONG_SECONDS = 360, 8 * 3600
CHECKPOINT_SECONDS = 900
SEED, TRAIN_BASE, DEV, FINAL = 7182, 1 << 61, 182_100_000, 182_300_000
RETENTION_DEV = RETENTION[:2]
STYLES = ("Easy", "Medium", "Grounded", "OpeningCrit", "Max", "Fixed", "CatchableRetreat")
LOADOUT = LoadoutOptions(BEDWARS_ARMOR, (12., 20.),
                         weapon_choices=(Weapon.WOOD_SWORD, Weapon.STONE_SWORD, Weapon.IRON_SWORD, Weapon.DIAMOND_SWORD))
SIZES = head_sizes()
FEATURES = OBSERVATION_SIZE + 8
ROLLOUT = 4096
LR = 3e-5
TOLERANCE, MIN_DELTA, PATIENCE = .125, .015, 6
COMPARISON = 182_200_000
AUDIT = 182_400_000
COMPARISON_TICKS = 96_000
PROMOTION_PAIRS = 64
APPROACH = ("Medium", "OpeningCrit", "CatchableRetreat")
PROMOTION_APPROACH = ("Medium", "OpeningCrit", "HeldoutRetreat")
PROFILES = {
    "current": ((30, 55, 15), .8, (0., -3., 0., -4., -3.2, -4.)),
    "gentle": ((40, 50, 10), .9, (0., -4.5, 0., -5.4, -4.7, -5.4)),
}


class History(BedwarsFeatures):
    """Retain the exact v3 two-action history alongside the new client features."""

    def __init__(self):
        super().__init__()
        self.previous_controls = (0.,) * 7

    def encode(self, observation):
        current = super().encode(observation)
        older, self.previous_controls = self.previous_controls, current[23:30]
        return (*current, *older, 0.)


def transplant(checkpoint, profile="current"):
    import torch
    from learning.action_study import FeedForward, SIZE
    from learning.curriculum_env import HEADS

    old = FeedForward(HEADS, temperatures=checkpoint["temperatures"])
    old.load_state_dict(checkpoint["policy"])
    expanded = FeedForward(SIZES, temperatures=(*checkpoint["temperatures"], 1., 1.), input_features=FEATURES)
    with torch.no_grad():
        first = expanded.encoder[0]
        first.weight.zero_()
        first.weight[:, :30].copy_(old.encoder[0].weight[:, :30])
        first.weight[:, OBSERVATION_SIZE:].copy_(old.encoder[0].weight[:, 30:SIZE])
        first.bias.copy_(old.encoder[0].bias)
        expanded.encoder[2].load_state_dict(old.encoder[2].state_dict())
        expanded.value.load_state_dict(old.value.state_dict())
        legacy = sum(HEADS)
        expanded.logits.weight.zero_()
        expanded.logits.weight[:legacy].copy_(old.logits.weight)
        expanded.logits.bias[:legacy].copy_(old.logits.bias)
        # Greedy starts at idle. Sampled starts with low, nonzero exploration.
        expanded.logits.bias[legacy:].copy_(torch.tensor(PROFILES[profile][2]))
    return old, expanded


def training_jobs(rng, count, *, profile="current", historical=False):
    weights, rehearsal_rate, _ = PROFILES[profile]
    for _ in range(count):
        seed = TRAIN_BASE + rng.randrange(1 << 50)
        side = rng.randrange(2)
        band = rng.choices(tuple(DISTANCES), weights)[0]
        rehearsal = band == "close" and rng.random() < rehearsal_rate
        rival = rng.choice(RETENTION_DEV if rehearsal else STYLES)
        caps = rng.choices(((80, 80), (50, 150), (120, 60)), (7, 2, 1))[0]
        yaw, motion = rng.choice((20, 60, 100)), rng.choice(tuple(MOTION))
        if historical and rng.random() < .15:
            rival = rng.choice(("FrozenV3", "FrozenV4"))
        if rehearsal:
            yield seed, side, rival, "rehearsal", (75, 75), 40, "still"
        else:
            yield seed, side, rival, band, caps, yaw, motion


def evaluation_jobs(final, *, compare=False, historical=False, audit=False):
    base = AUDIT if audit else FINAL if final else COMPARISON if compare else DEV
    pairs = PROMOTION_PAIRS if final else 12 if compare else 8
    retention_styles = (*RETENTION_DEV, "Counterstep") if final or compare else RETENTION_DEV
    approach_styles = (APPROACH if audit else PROMOTION_APPROACH) if final else (
        APPROACH if compare else ("Medium", "Grounded"))
    if historical and final:
        approach_styles += ("FrozenV3", "FrozenV4")
    for i in range(pairs):
        for side in (0, 1):
            for style in retention_styles:
                yield base + i, side, style, "rehearsal", (75, 75), 40, "still"
            for j, style in enumerate(approach_styles):
                caps = ((80, 80), (35, 150), (120, 45))[i % 3]
                yield base + (j + 1) * 1000 + i, side, style, "approach", caps, (20, 60, 100)[i % 3], tuple(MOTION)[i % 4]


def quality(rows):
    cells = [r for r in rows if r["band"] == "approach"]
    return mean(r["win"] - .35 * r["timeout"] + (r["dealt"] - r["received"]) / 50 for r in cells)


def retention(rows, baseline):
    gates = {}
    for mode, style in sorted({(r["mode"], r["style"]) for r in baseline if r["band"] == "rehearsal"}):
        def cell(source):
            return [r for r in source if (r["band"], r["mode"], r["style"]) == ("rehearsal", mode, style)]

        new, old = cell(rows), cell(baseline)
        gates[f"{style}/{mode}"] = (
            mean(r["win"] for r in new) + TOLERANCE >= mean(r["win"] for r in old)
            and mean(r["timeout"] for r in new) <= mean(r["timeout"] for r in old) + TOLERANCE
            and mean(r["dealt"] - r["received"] for r in new) >= mean(r["dealt"] - r["received"] for r in old) - 3)
    return gates


def progress_score(rows):
    close = [r for r in rows if r["band"] == "rehearsal"]
    return .7 * quality(rows) + .3 * mean(
        r["win"] - .35 * r["timeout"] + (r["dealt"] - r["received"]) / 50 for r in close)


def paired_interval(rows, baseline, measure):
    """Bootstrap seed clusters so the two mirrored seats are never independent draws."""
    keyed = {(r["seed"], r["side"], r["style"], r["mode"], r["band"]): r for r in baseline}
    clusters = defaultdict(list)
    for r in rows:
        key = (r["seed"], r["side"], r["style"], r["mode"], r["band"])
        b = keyed.pop(key)
        clusters[r["seed"]].append(measure(r) - measure(b))
    if keyed or len(clusters) < PROMOTION_PAIRS or any(len(group) != 2 for group in clusters.values()):
        raise ValueError("promotion requires paired evidence from the full seed suite")
    values = [mean(group) for _, group in sorted(clusters.items())]
    rng = Random(82901)
    draws = sorted(mean(rng.choices(values, k=len(values))) for _ in range(2000))
    return dict(estimate=mean(values), low=draws[49], high=draws[1949], duels=len(rows), seeds=len(values))


def promotion(rows, baseline, *, approach_styles=PROMOTION_APPROACH):
    results = {}
    for mode in ("greedy", "sampled"):
        for style in RETENTION:
            cells = [[r for r in data if (r["band"], r["style"], r["mode"]) == ("rehearsal", style, mode)]
                     for data in (rows, baseline)]
            win = paired_interval(*cells, lambda r: r["win"])
            timeout = paired_interval(*cells, lambda r: r["timeout"])
            margin = paired_interval(*cells, lambda r: r["dealt"] - r["received"])
            results[f"{style}/{mode}"] = dict(win=win, timeout=timeout, hp_margin=margin,
                passed=win["low"] >= -TOLERANCE and timeout["high"] <= TOLERANCE and margin["low"] >= -3)
        cells = [[r for r in data if r["band"] == "approach" and r["mode"] == mode
                  and r["style"] in approach_styles] for data in (rows, baseline)]
        aggregate = paired_interval(*cells, lambda r: r["win"] - .35 * r["timeout"] + (r["dealt"] - r["received"]) / 50)
        by_style = {}
        for style in approach_styles:
            style_cells = [[r for r in data if r["style"] == style] for data in cells]
            by_style[style] = paired_interval(*style_cells, lambda r: r["win"])
        results[f"approach/{mode}"] = dict(score=aggregate, style_wins=by_style,
            passed=aggregate["low"] > MIN_DELTA and all(r["low"] >= -TOLERANCE for r in by_style.values()))
    return results


def train(root, compare, profile, historical, audit_only=False):
    import torch
    from learning.action_study import FeedForward, StudyCollector
    from learning.curriculum import optimize, summary
    from learning.curriculum_env import HEADS, Match
    from learning.pilot import GAE, GAMMA

    started = monotonic()
    limit = COMPARISON_SECONDS if compare or audit_only else LONG_SECONDS
    reserve = 0 if compare or audit_only else min(480, limit / 4)
    interval = CHECKPOINT_SECONDS
    deadline = started + limit - reserve
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    torch.manual_seed(SEED)
    rng = Random(SEED)
    sampler = torch.Generator().manual_seed(SEED + 1)
    paths = {version: frozen_weights(version, WEIGHTS) for version in HASHES}
    checkpoints = {name: torch.load(path, weights_only=True, map_location="cpu") for name, path in paths.items()}
    legacy, policy = transplant(checkpoints["v3"], profile)
    v4 = FeedForward(HEADS, temperatures=checkpoints["v4"]["temperatures"])
    v4.load_state_dict(checkpoints["v4"]["policy"])
    optimizer = torch.optim.Adam(policy.parameters(), lr=LR, eps=1e-5)
    ticks = updates = 0
    new_counts = Counter()
    selected_update = 0

    def check():
        if (root / "stop.request").exists():
            raise Stopped
        if monotonic() >= deadline:
            raise Budget

    def phase(name):
        write_json(root / "status.json", dict(state="running", phase=name, pid=os.getpid()))

    class Historical:
        def __init__(self, style, seed):
            from learning.curriculum_env import Features
            self.model = legacy if style == "FrozenV3" else v4
            self.features = Features()
            self.older = (0.,) * 7
            self.random = torch.Generator().manual_seed(seed)

        @torch.no_grad()
        def act(self, observation):
            from learning.curriculum_env import controls
            values = self.features.encode(observation)
            logits, _, _ = self.model(torch.tensor((*values, *self.older, 0.)), None)
            self.older = values[-7:]
            choices = tuple(torch.multinomial(h.softmax(-1), 1, generator=self.random).item()
                            for h in logits.split(HEADS))
            self.features.last_action = choices
            return controls(observation, choices)

    class DuelMatch(Match):
        def __init__(self, job):
            seed, side, style, band, caps, yaw, momentum = job
            distance = DISTANCES["close" if band == "rehearsal" else band][0]
            kwargs = {}
            if band != "rehearsal":
                kwargs = dict(loadouts=(LOADOUT, LOADOUT), role_rtt_caps=caps)
            scheduler, opponent_seeds, self.rtt = scenario(
                seed, bool(side), caps[0], TargetingYaw.BODY, half_separation=tuple(x / 2 for x in distance),
                yaw_offset=yaw, approach_motion=MOTION[momentum], **kwargs)
            rival = Historical(style, opponent_seeds[1]) if style.startswith("Frozen") else rival_for(style, opponent_seeds[1])
            super().__init__(scheduler, side, getattr(rival, "act", rival), seed)
            self.band, self.style = band, style

        def result(self):
            return dict(**super().result(), band=self.band, style=self.style, rtt=self.rtt,
                        starting_health=self.starting_health)

    class ReferenceCollector(StudyCollector):
        make_match = staticmethod(DuelMatch)

    class ExpandedCollector(ReferenceCollector):
        @staticmethod
        def make_match(job):
            match = DuelMatch(job)
            match.features = History()
            match.actions = [Counter() for _ in SIZES]
            return match

        def encode(self, match, observation):
            return match.features.encode(observation)

        def execute(self, match, observation, picked):
            return tuple(picked)

        def apply_controls(self, match, observation, executed):
            match.features.record(executed)
            return decode(observation, executed)

    def evaluate(label, model, *, final=False, comparison=False):
        rows = []
        cls = ExpandedCollector if model.heads == SIZES else ReferenceCollector
        for sampled, mode in ((False, "greedy"), (True, "sampled")):
            gen = torch.Generator().manual_seed((FINAL if final else DEV) + 83)
            class PairedCollector(cls):
                def decide(self, heads, observations, hidden, updated, active):
                    if not self.sampled:
                        return super().decide(heads, observations, hidden, updated, active)
                    streams = []
                    for match, _ in active:
                        if not hasattr(match, "eval_random"):
                            match.eval_random = Random(match.sample_seed + 537)
                        streams.append(match.eval_random)
                    probabilities = [h.softmax(-1).cumsum(-1) for h in heads]
                    uniforms = torch.tensor([[rng.random() for rng in streams] for _ in HEADS])
                    if len(heads) > len(HEADS):
                        extra = []
                        for match, _ in active:
                            if not hasattr(match, "eval_extra"):
                                match.eval_extra = Random(match.sample_seed + 1213)
                            extra.append(match.eval_extra)
                        uniforms = torch.cat((uniforms, torch.tensor([[rng.random() for rng in extra]
                                                                      for _ in heads[len(HEADS):]])))
                    picks = torch.stack([torch.searchsorted(p.contiguous(), u[:, None].contiguous()).flatten()
                                         .clamp_max(p.shape[1] - 1) for p, u in zip(probabilities, uniforms)], dim=1)
                    return picks.tolist(), [0.] * len(active), [None] * len(active)

            collector = PairedCollector(model, gen, check, False, sampled=sampled)
            for match in collector.collect(evaluation_jobs(final, compare=comparison, historical=historical,
                                                          audit=audit_only)):
                rows.append(dict(**match.result(), mode=mode))
        write_json(root / f"{label}.json", rows)
        for band, style, mode in sorted({(r["band"], r["style"], r["mode"]) for r in rows}):
            cell = [r for r in rows if (r["band"], r["style"], r["mode"]) == (band, style, mode)]
            event(root, "evaluation", phase="heldout" if final else "development", label=label, ticks=ticks,
                  style=f"{style}/{band}", mode=mode, wins=sum(r["win"] for r in cell), matches=len(cell),
                  timeouts=sum(r["timeout"] for r in cell), dealt=mean(r["dealt"] for r in cell),
                  received=mean(r["received"] for r in cell))
        return rows

    def save(name):
        path = root / name
        temporary = path.with_suffix(".pt.tmp")
        torch.save(dict(schema=SCHEMA, heads=SIZES, features=FEATURES, temperatures=(*checkpoints["v3"]["temperatures"], 1., 1.),
                        policy=policy.state_dict(), optimizer=optimizer.state_dict(), ticks=ticks, updates=updates,
                        seed=SEED, profile=profile, rng=rng.getstate(), sampler=sampler.get_state(), torch_rng=torch.get_rng_state()),
                   temporary)
        temporary.replace(path)

    def update():
        nonlocal ticks, updates
        start = monotonic()
        collector = ExpandedCollector(policy, sampler, check, False, training=True, sampled=True)
        bouts, steps = [], 0
        while steps < ROLLOUT:
            batch = collector.collect(training_jobs(rng, 6, profile=profile, historical=historical))
            bouts.extend(batch)
            steps += sum(m.ticks for m in batch)
        check()
        audit = defaultdict(list)
        optimize(policy, optimizer, [m.trajectory for m in bouts], audit=audit,
                 gamma=GAMMA, gae_lambda=GAE, entropy_weight=.004)
        stats = {k: mean(v) for k, v in audit.items()}
        if not all(isfinite(x) for x in stats.values()) or not all(torch.isfinite(p).all() for p in policy.parameters()):
            raise FloatingPointError("nonfinite PPO update")
        ticks += steps
        updates += 1
        report = summary(bouts)
        for i, name in enumerate(ACTION_NAMES):
            if i < len(HEADS):
                continue
            counts = sum((m.actions[i] for m in bouts), Counter())
            report["actions"][name] = [counts[k] / sum(counts.values()) for k in range(SIZES[i])]
            new_counts.update({f"{name}/{k}": n for k, n in counts.items()})
        save(f"{profile}-latest.pt" if compare else "latest.pt")
        event(root, "update", phase=profile, ticks=ticks, update=updates,
              ticks_per_second=round(steps / (monotonic() - start)), ppo=stats, **report)
    write_json(root / "manifest.json", dict(
        commit=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        torch=str(torch.__version__), baseline_hashes=HASHES, seed=SEED, dev=DEV, final=FINAL,
        comparison_base=COMPARISON, archive_audit_base=AUDIT, train_base=TRAIN_BASE, max_seconds=limit,
        comparison=compare, archive_audit=audit_only,
        profiles=PROFILES, chosen_profile=profile, historical_fraction=.15 if historical else 0.,
        schema=SCHEMA, heads=SIZES, features=FEATURES, loadouts=dict(health=LOADOUT.health,
        weapons=[w.value for w in LOADOUT.weapon_choices], armor_profiles=len(BEDWARS_ARMOR)),
        max_attack_presses=1, lr=LR, gamma=GAMMA, gae=GAE, entropy=.004, checkpoint_seconds=interval,
        patience=PATIENCE, tolerance=TOLERANCE, min_delta=MIN_DELTA, promotion_pairs=PROMOTION_PAIRS))
    if audit_only:
        phase("archive_audit")
        archive = Path("out/bedwars-smoke-v1/latest.pt")
        policy.load_state_dict(torch.load(archive, weights_only=True)["policy"])
        baseline = evaluate("audit-v3", legacy, final=True)
        evaluate("audit-v4", v4, final=True)
        archived = evaluate("audit-original-latest", policy, final=True)
        write_json(root / "result.json", dict(archive_evidence=promotion(archived, baseline, approach_styles=APPROACH),
                   elapsed_s=round(monotonic() - started, 2)))
        return "archive_audit_complete"

    if compare:
        phase("comparison")
        baseline_rows = evaluate("compare-v3", legacy, comparison=True)
        records = {}
        for profile in PROFILES:
            torch.manual_seed(SEED)
            rng.seed(SEED)
            sampler.manual_seed(SEED + 1)
            ticks = updates = 0
            new_counts.clear()
            _, policy = transplant(checkpoints["v3"], profile)
            optimizer = torch.optim.Adam(policy.parameters(), lr=LR, eps=1e-5)
            save(f"{profile}-initial.pt")
            while ticks < COMPARISON_TICKS:
                update()
            records[profile] = dict(ticks=ticks, updates=updates)
        for profile in PROFILES:
            initial = torch.load(root / f"{profile}-initial.pt", weights_only=True)
            policy.load_state_dict(initial["policy"])
            initial_rows = evaluate(f"compare-{profile}-initial", policy, comparison=True)
            final = torch.load(root / f"{profile}-latest.pt", weights_only=True)
            ticks = final["ticks"]
            policy.load_state_dict(final["policy"])
            rows = evaluate(f"compare-{profile}", policy, comparison=True)
            records[profile].update(initial=progress_score(initial_rows), trained=progress_score(rows),
                                    approach=quality(rows), retention=retention(rows, baseline_rows))
        archive = Path("out/bedwars-smoke-v1/latest.pt")
        if archive.is_file():
            policy.load_state_dict(torch.load(archive, weights_only=True)["policy"])
            evaluate("compare-original-latest", policy, comparison=True)
        baseline = progress_score(baseline_rows)
        ready = [name for name, row in records.items() if row["trained"] >= row["initial"] + MIN_DELTA
                 and row["trained"] >= baseline - .05]
        recommended = max(ready, key=lambda name: records[name]["trained"]) if ready else None
        write_json(root / "result.json", dict(comparison=records, baseline=baseline, recommended=recommended,
                   continuation_ready=recommended is not None, elapsed_s=round(monotonic() - started, 2)))
        return "comparison_complete"

    phase("development_baseline")
    save("initial.pt")
    baseline = evaluate("dev-v3", legacy)
    best = float("-inf")
    watermark = progress_score(baseline)
    stale = 0
    next_eval = monotonic() + interval
    reason = "wall_clock_limit"
    phase("training")
    last_evaluated = 0
    try:
        while True:
            check()
            update()
            if monotonic() >= next_eval:
                label = f"checkpoint-{updates:06}"
                save(f"{label}.pt")
                rows = evaluate(label, policy)
                gates, score = retention(rows, baseline), progress_score(rows)
                if score > best:
                    best, selected_update = score, updates
                    save("selected.pt")
                if score >= watermark + MIN_DELTA:
                    watermark, stale = score, 0
                else:
                    stale += 1
                last_evaluated = updates
                event(root, "selection", update=updates, selected=selected_update, retention=gates,
                      score=score, stale=stale)
                if stale >= PATIENCE:
                    reason = "stagnation"
                    break
                next_eval = monotonic() + interval
    except Budget:
        pass
    deadline = started + limit
    if updates > last_evaluated:
        label = f"checkpoint-{updates:06}"
        save(f"{label}.pt")
        rows = evaluate(label, policy)
        if progress_score(rows) > best:
            selected_update = updates
            save("selected.pt")
    if not selected_update:
        raise RuntimeError("no completed training checkpoint")
    phase("heldout")
    chosen = torch.load(root / "selected.pt", weights_only=True)
    policy.load_state_dict(chosen["policy"])
    old = evaluate("final-v3", legacy, final=True)
    candidate = evaluate("final-selected", policy, final=True)
    gates = promotion(candidate, old)
    promoted = all(gate["passed"] for gate in gates.values())
    if promoted:
        import shutil
        temporary = root / "promoted.pt.tmp"
        shutil.copyfile(root / "selected.pt", temporary)
        temporary.replace(root / "promoted.pt")
    write_json(root / "result.json", dict(reason=reason, ticks=ticks, updates=updates,
               selected_update=selected_update, promotion=gates, promoted=promoted,
               expanded_action_counts=new_counts, elapsed_s=round(monotonic() - started, 2)))
    return reason


def worker(root, compare, profile, historical, fd, audit_only=False):
    os.fstat(fd)

    def stop(*_):
        (root / "stop.request").touch()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    state = "finished"
    try:
        reason = train(root, compare, profile, historical, audit_only)
    except Stopped:
        state, reason = "stopped", "requested"
    except Budget:
        state, reason = "incomplete", "wall_clock_limit_before_final_evaluation"
    except Exception as error:
        state, reason = "failed", str(error)
        raise
    finally:
        event(root, "complete", state=state, reason=reason)
        write_json(root / "status.json", dict(state=state, reason=reason))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("start", "status", "progress", "stop", "_worker"))
    parser.add_argument("--output", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--compare", "--smoke", dest="compare", action="store_true")
    mode.add_argument("--audit", action="store_true")
    parser.add_argument("--profile", choices=tuple(PROFILES), default="gentle")
    parser.add_argument("--historical", action="store_true")
    parser.add_argument("--lock-fd", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()
    root = args.output.resolve()
    out = Path("out").resolve()
    if root == out or not root.is_relative_to(out):
        parser.error("choose a new run directory under out/")
    if args.command == "start":
        for name in HASHES:
            frozen_weights(name, WEIGHTS)
        options = ["--profile", args.profile]
        if args.compare:
            if args.historical:
                parser.error("the matched comparison uses scripted opponents")
            options.append("--compare")
        elif args.audit:
            if not Path("out/bedwars-smoke-v1/latest.pt").is_file():
                parser.error("the original smoke checkpoint is required for this audit")
            options.append("--audit")
            if args.historical:
                options.append("--historical")
        else:
            verdict = out / "bedwars-comparison-v2" / "result.json"
            recommendation = json.loads(verdict.read_text()) if verdict.is_file() else {}
            if not recommendation.get("continuation_ready") or recommendation["recommended"] != args.profile:
                parser.error("use the profile recommended by the completed bedwars-comparison-v2 run")
            if args.historical:
                options.append("--historical")
        launch_worker(root, MODULE, options)
    elif args.command == "_worker":
        worker(root, args.compare, args.profile, args.historical, args.lock_fd, args.audit)
    elif args.command == "progress":
        show_progress(root)
    else:
        show_status(root, stop=args.command == "stop")


if __name__ == "__main__":
    main()
