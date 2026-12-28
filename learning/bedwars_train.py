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
SMOKE_SECONDS, LONG_SECONDS = 450, 8 * 3600
SEED, TRAIN_BASE, DEV, FINAL = 7182, 1 << 61, 181_100_000, 181_200_000
RETENTION_DEV = RETENTION[:2]
STYLES = ("Easy", "Medium", "Grounded", "OpeningCrit", "Max", "Fixed", "CatchableRetreat")
LOADOUT = LoadoutOptions(BEDWARS_ARMOR, (12., 20.),
                         weapon_choices=(Weapon.WOOD_SWORD, Weapon.STONE_SWORD, Weapon.IRON_SWORD, Weapon.DIAMOND_SWORD))
SIZES = head_sizes()
FEATURES = OBSERVATION_SIZE + 8
ROLLOUT = 4096
LR = 3e-5
TOLERANCE, MIN_DELTA, PATIENCE = .125, .015, 6


class History(BedwarsFeatures):
    """Retain the exact v3 two-action history alongside the new client features."""

    def __init__(self):
        super().__init__()
        self.previous_controls = (0.,) * 7

    def encode(self, observation):
        current = super().encode(observation)
        older, self.previous_controls = self.previous_controls, current[23:30]
        return (*current, *older, 0.)


def transplant(checkpoint):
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
        expanded.logits.bias[legacy:].copy_(torch.tensor([0., -3., 0., -4., -3.2, -4.]))
    return old, expanded


def training_jobs(rng, count):
    for _ in range(count):
        seed = TRAIN_BASE + rng.randrange(1 << 50)
        side = rng.randrange(2)
        band = rng.choices(tuple(DISTANCES), (30, 55, 15))[0]
        if band == "close" and rng.random() < .8:
            yield seed, side, rng.choice(RETENTION_DEV), "rehearsal", (75, 75), 40, "still"
        else:
            rival = rng.choice(STYLES)
            caps = rng.choices(((80, 80), (50, 150), (120, 60)), (7, 2, 1))[0]
            yield seed, side, rival, band, caps, rng.choice((20, 60, 100)), rng.choice(tuple(MOTION))


def evaluation_jobs(final):
    base = FINAL if final else DEV
    for i in range(6 if final else 4):
        for side in (0, 1):
            for style in (*RETENTION_DEV, "Counterstep") if final else RETENTION_DEV:
                yield base + i, side, style, "rehearsal", (75, 75), 40, "still"
            for j, style in enumerate(("Medium", "OpeningCrit", "CatchableRetreat") if final else ("Medium", "Grounded")):
                caps = ((80, 80), (35, 150), (120, 45))[i % 3]
                yield base + (j + 1) * 100 + i, side, style, "approach", caps, (20, 60, 100)[i % 3], tuple(MOTION)[i % 4]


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


def train(root, smoke):
    import torch
    from learning.action_study import FeedForward, StudyCollector
    from learning.curriculum import optimize, summary
    from learning.curriculum_env import HEADS, Match
    from learning.pilot import GAE, GAMMA

    started = monotonic()
    limit = SMOKE_SECONDS if smoke else LONG_SECONDS
    reserve = 95 if smoke else 120
    interval = 90 if smoke else 900
    deadline = started + limit - reserve
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    torch.manual_seed(SEED)
    rng = Random(SEED)
    sampler = torch.Generator().manual_seed(SEED + 1)
    paths = {version: frozen_weights(version, WEIGHTS) for version in HASHES}
    checkpoints = {name: torch.load(path, weights_only=True, map_location="cpu") for name, path in paths.items()}
    legacy, policy = transplant(checkpoints["v3"])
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
            rival = rival_for(style, opponent_seeds[1])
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

    def evaluate(label, model, *, final=False):
        rows = []
        cls = ExpandedCollector if model.heads == SIZES else ReferenceCollector
        for sampled, mode in ((False, "greedy"), (True, "sampled")):
            gen = torch.Generator().manual_seed((FINAL if final else DEV) + 83)
            collector = cls(model, gen, check, False, sampled=sampled)
            for match in collector.collect(evaluation_jobs(final)):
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
                        seed=SEED, rng=rng.getstate(), sampler=sampler.get_state(), torch_rng=torch.get_rng_state()),
                   temporary)
        temporary.replace(path)

    write_json(root / "manifest.json", dict(
        commit=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(), torch=str(torch.__version__),
        baseline_hashes=HASHES, seed=SEED, dev=DEV, final=FINAL, train_base=TRAIN_BASE, max_seconds=limit,
        schema=SCHEMA, heads=SIZES, features=FEATURES, loadouts=dict(health=LOADOUT.health,
        weapons=[w.value for w in LOADOUT.weapon_choices], armor_profiles=len(BEDWARS_ARMOR)),
        max_attack_presses=1, distance_weights=(30, 55, 15), rehearsal_given_close=.8,
        lr=LR, gamma=GAMMA, gae=GAE, entropy=.004, checkpoint_seconds=interval, patience=PATIENCE,
        tolerance=TOLERANCE, min_delta=MIN_DELTA, smoke=smoke))
    phase("development_baseline")
    save("initial.pt")
    save("selected.pt")
    baseline = evaluate("dev-v3", legacy)
    best = quality(baseline)
    stale = 0
    next_eval = monotonic() + interval
    reason = "wall_clock_limit"
    phase("training")
    try:
        while True:
            check()
            start = monotonic()
            collector = ExpandedCollector(policy, sampler, check, False, training=True, sampled=True)
            bouts, steps = [], 0
            while steps < ROLLOUT:
                batch = collector.collect(training_jobs(rng, 6))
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
            save("latest.pt")
            event(root, "update", phase="training", ticks=ticks, update=updates,
                  ticks_per_second=round(steps / (monotonic() - start)), ppo=stats, **report)
            if monotonic() >= next_eval:
                label = f"checkpoint-{updates:06}"
                save(f"{label}.pt")
                rows = evaluate(label, policy)
                gates, score = retention(rows, baseline), quality(rows)
                improved = all(gates.values()) and score >= best + MIN_DELTA
                if improved:
                    best, stale, selected_update = score, 0, updates
                    save("selected.pt")
                else:
                    stale += 1
                event(root, "selection", update=updates, selected=selected_update, retention=gates, score=score, stale=stale)
                if stale >= PATIENCE:
                    reason = "stagnation"
                    break
                next_eval = monotonic() + interval
    except Budget:
        pass
    deadline = started + limit
    phase("heldout")
    chosen = torch.load(root / "selected.pt", weights_only=True)
    policy.load_state_dict(chosen["policy"])
    old = evaluate("final-v3", legacy, final=True)
    evaluate("final-v4", v4, final=True)
    candidate = evaluate("final-selected", policy, final=True)
    policy.load_state_dict(torch.load(root / "latest.pt", weights_only=True)["policy"])
    latest = evaluate("final-latest", policy, final=True)
    result = dict(reason=reason, ticks=ticks, updates=updates, selected_update=selected_update,
                  retention=retention(candidate, old), latest_retention=retention(latest, old),
                  candidate_quality=quality(candidate), latest_quality=quality(latest), v3_quality=quality(old),
                  expanded_action_counts=new_counts, elapsed_s=round(monotonic() - started, 2))
    result["smoke_passed"] = (updates >= 2 and all(result["retention"].values())
                              and all(new_counts[f"{head}/{value}"] > 0
                                      for head, size in zip(ACTION_NAMES[-2:], SIZES[-2:]) for value in range(size)))
    write_json(root / "result.json", result)
    return reason


def worker(root, smoke, fd):
    os.fstat(fd)

    def stop(*_):
        (root / "stop.request").touch()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    state = "finished"
    try:
        reason = train(root, smoke)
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
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--lock-fd", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()
    root = args.output.resolve()
    out = Path("out").resolve()
    if root == out or not root.is_relative_to(out):
        parser.error("choose a new run directory under out/")
    if args.command == "start":
        for name in HASHES:
            frozen_weights(name, WEIGHTS)
        if not args.smoke:
            verdict = out / "bedwars-smoke-v1" / "result.json"
            if not verdict.is_file() or not json.loads(verdict.read_text()).get("smoke_passed"):
                parser.error("complete and pass out/bedwars-smoke-v1 first")
        launch_worker(root, MODULE, ["--smoke"] if args.smoke else [])
    elif args.command == "_worker":
        worker(root, args.smoke, args.lock_fd)
    elif args.command == "progress":
        show_progress(root)
    else:
        show_status(root, stop=args.command == "stop")


if __name__ == "__main__":
    main()
