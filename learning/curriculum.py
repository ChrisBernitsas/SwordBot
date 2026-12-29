"""Bounded local PPO curriculum. Run as a detached process with a fresh output directory."""

import argparse
from collections import Counter, defaultdict
from dataclasses import replace
import json
from pathlib import Path
import platform
from random import Random
from statistics import mean
import subprocess
from time import monotonic, perf_counter

import torch

from learning.curriculum_env import (FEATURES, GATES, HEAD_NAMES, HEADS, PITCH, STAGES, YAW, Features, Match,
                                     bearing, controls, opponent_for)
from learning.pilot import Decision, LR, Policy, WIDTH, optimize
from learning.pilot_env import scenario
from physics.duel import TargetingYaw

DEV, HOLDOUT, TRAIN = 98_100_000, 98_200_000, 1 << 54
GAMMA, GAE, ENTROPY = 1., .97, .005
INTERVAL = 45_000
ROLLOUT = 4096
BATCH = 12
STAGNATION = 7


class Deadline(Exception):
    pass


class Clock:
    def __init__(self, seconds):
        self.start = monotonic()
        self.end = self.start + seconds

    def check(self, reserve=0):
        if monotonic() >= self.end - reserve:
            raise Deadline

    def elapsed(self):
        return round(monotonic() - self.start, 3)


def new_match(job):
    seed, side, rival, max_rtt, geometry = job
    scheduler, seeds, _ = scenario(seed, bool(side), max_rtt, TargetingYaw.BODY, **geometry)
    return Match(scheduler, side, opponent_for(rival, seeds[1]), seed)


class Collector:
    """Suspend independent schedulers at their real client input boundaries."""

    def __init__(self, policy, batch, generator, profile, check, *, training=False, sampled=False):
        self.policy = policy
        self.batch = batch
        self.generator = generator
        self.profile = profile
        self.check = check
        self.training = training
        self.sampled = sampled

    def advance(self, match, exchange=None, action=None):
        start = perf_counter()
        while not match.outcome:
            if exchange is None:
                exchange = match.scheduler.step_inputs()
            try:
                player, _ = exchange.send(action)
            except StopIteration as end:
                match.finish_tick(end.value, self.training)
                action = exchange = None
                continue
            if player == match.player:
                self.profile["simulator_seconds"] += perf_counter() - start
                return exchange
            action = match.rival(match.scheduler.observe(player))
        self.profile["simulator_seconds"] += perf_counter() - start
        return None

    def advance_group(self, pending):
        return [self.advance(*row) for row in pending]

    def choose(self, heads, observations, hidden, updated):
        if self.sampled:
            logs = [head.log_softmax(-1) for head in heads]
            picks = [torch.multinomial(head.exp(), 1, generator=self.generator) for head in logs]
            probabilities = sum(head.gather(1, index) for head, index in zip(logs, picks)).flatten().tolist()
            return torch.cat(picks, dim=1).tolist(), probabilities
        choices = torch.stack([head.argmax(-1) for head in heads], dim=1).tolist()
        return choices, [0.] * len(observations)

    head_sizes = HEADS

    def encode(self, match, observation):
        return match.features.encode(observation)

    def decide(self, heads, observations, hidden, updated, active):
        choices, probabilities = self.choose(heads, observations, hidden, updated)
        return choices, probabilities, [None] * len(choices)

    def execute(self, match, observation, picked):
        return tuple(picked)

    def apply_controls(self, match, observation, executed):
        action = controls(observation, executed)
        match.features.last_action = executed
        return action

    make_match = staticmethod(new_match)

    def infer(self, features, hidden, observations, active):
        logits, estimates, updated = self.policy(features, hidden)
        heads = [head.squeeze(1) for head in logits.split(self.head_sizes, dim=-1)]
        choices, probabilities, masks = self.decide(heads, observations, hidden, updated, active)
        return choices, probabilities, masks, estimates, updated

    @torch.no_grad()
    def collect(self, jobs):
        jobs = iter(jobs)
        active, results = [], []
        while True:
            self.check()
            while len(active) < self.batch:
                pending = []
                for _ in range(self.batch - len(active)):
                    job = next(jobs, None)
                    if job is None:
                        break
                    match = self.make_match(job)
                    match.hidden = torch.zeros(WIDTH)
                    pending.append((match, None, None))
                if not pending:
                    break
                for (match, _, _), exchange in zip(pending, self.advance_group(pending), strict=True):
                    if exchange is None:
                        results.append(match)
                    else:
                        active.append((match, exchange))
            if not active:
                return results

            start = perf_counter()
            observations = [match.scheduler.observe(match.player) for match, _ in active]
            values = [self.encode(match, obs) for (match, _), obs in zip(active, observations)]
            self.profile["observation_seconds"] += perf_counter() - start
            start = perf_counter()
            features = torch.tensor(values, dtype=torch.float32).unsqueeze(1)
            hidden = torch.stack([match.hidden for match, _ in active]).unsqueeze(0)
            choices, probabilities, masks, estimates, updated = self.infer(features, hidden, observations, active)
            self.profile["inference_seconds"] += perf_counter() - start
            self.profile["inference_batches"] += 1
            self.profile["decisions"] += len(active)

            next_active, pending = [], []
            for i, ((match, exchange), observation, picked) in enumerate(zip(active, observations, choices)):
                start = perf_counter()
                executed = self.execute(match, observation, picked)
                action = self.apply_controls(match, observation, executed)
                for histogram, index in zip(match.actions, executed):
                    histogram[index] += 1
                match.taps += action.attack_presses
                if self.training:
                    match.trajectory.append(Decision(values[i], match.hidden, tuple(picked),
                                                     probabilities[i], float(estimates[i, 0]), active_heads=masks[i]))
                match.hidden = updated[0, i].clone()
                self.profile["control_seconds"] += perf_counter() - start
                pending.append((match, exchange, action))
            for (match, _, _), exchange in zip(pending, self.advance_group(pending), strict=True):
                if exchange is None:
                    results.append(match)
                else:
                    next_active.append((match, exchange))
            active = next_active


def summary(matches):
    rows = [match.result() for match in matches]
    counts = [sum((match.actions[i] for match in matches), Counter()) for i in range(len(HEADS))]
    taps = sum(row["taps"] for row in rows)
    return dict(matches=len(rows), wins=sum(r["win"] for r in rows), timeouts=sum(r["timeout"] for r in rows),
                win_rate=mean(r["win"] for r in rows), timeout_rate=mean(r["timeout"] for r in rows),
                dealt=mean(r["dealt"] for r in rows), received=mean(r["received"] for r in rows),
                targeting=sum(r["requests"] for r in rows) / taps if taps else None,
                hit_per_tap=sum(r["hits"] for r in rows) / taps if taps else None,
                duel_ticks=mean(r["ticks"] for r in rows), reward=mean(r["reward"] for r in rows),
                actions={name: [histogram[j] / (sum(histogram.values()) or 1) for j in range(size)]
                         for name, histogram, size in zip(HEAD_NAMES, counts, HEADS)},
                seat_wins=[sum(r["win"] for r in rows if r["side"] == side) for side in (0, 1)])


def jobs_for(style, first, pairs, *, high=False):
    return [(first + i, side, style, 150 if high else 75,
             dict(half_separation=(1.3, 3), yaw_offset=40))
            for i in range(pairs) for side in (0, 1)]


def score(rows, target):
    # Weaker mode limits promotion. Damage margin provides a tie-breaker and
    # detects progress before policies can finish full duels.
    win_floor, timeout_ceiling = target
    gate = all(r["win_rate"] >= win_floor and r["timeout_rate"] <= timeout_ceiling for r in rows)
    quality = min(r["win_rate"] - .35 * r["timeout_rate"] + .15 * (r["dealt"] - r["received"]) / 20
                  for r in rows)
    return gate, quality


def warm_aim(policy, seed, check, *, samples=3072, extra_features=()):
    """Teach the bounded mouse encoding from synthetic client poses only."""
    rng = Random(seed + 18201)
    features, yaw_labels, pitch_labels = [], [], []
    for i in range(samples):
        check()
        scheduler, _, _ = scenario(TRAIN + i, False, 0, TargetingYaw.BODY)
        observation = scheduler.observe(0)
        own = observation.own
        # Balance acquisition poses with corrections near the crosshair.
        yaw_range, pitch_range = rng.choice(((175, 32), (25, 10), (6, 3)))
        _, _, _, _, aim_yaw, aim_pitch = bearing(observation)
        observation = replace(observation, own=replace(
            own, yaw=own.yaw + aim_yaw + rng.uniform(-yaw_range, yaw_range),
            pitch=own.pitch + aim_pitch + rng.uniform(-pitch_range, pitch_range)))
        _, _, _, _, yaw, pitch = bearing(observation)
        features.append(Features().encode(observation) + extra_features)
        yaw_labels.append(min(range(len(YAW)), key=lambda i: abs(YAW[i] * .15 - yaw)))
        pitch_labels.append(min(range(len(PITCH)), key=lambda i: abs(PITCH[i] * .15 - pitch)))
    xs = torch.tensor(features).unsqueeze(1)
    yaws, pitches = torch.tensor(yaw_labels), torch.tensor(pitch_labels)
    optimizer = torch.optim.Adam(policy.parameters(), lr=.002)
    for _ in range(14):
        for ids in torch.randperm(len(xs)).split(128):
            check()
            logits, _, _ = policy(xs[ids], torch.zeros(1, len(ids), WIDTH))
            yaw_head, pitch_head, *_ = logits[:, 0].split(policy.heads, dim=-1)
            loss = (torch.nn.functional.cross_entropy(yaw_head, yaws[ids])
                    + torch.nn.functional.cross_entropy(pitch_head, pitches[ids]))
            optimizer.zero_grad()
            loss.backward()
            # Only mouse heads and shared features receive a supervision signal.
            optimizer.step()


def run(args):
    output = args.output.resolve()
    if not output.is_relative_to(Path("out").resolve()):
        raise ValueError("use a fresh output directory under ignored out/")
    output.mkdir()
    clock = Clock(args.seconds)
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    torch.manual_seed(args.seed)
    policy = Policy(FEATURES, HEADS, scripted_prior=False)
    rng = Random(args.seed)
    generator = torch.Generator().manual_seed(args.seed + 24573)
    ticks = update = seen_matches = 0
    stage = 0
    best, meaningful_best, stagnant = -float("inf"), -float("inf"), 0
    reserve = 10 if args.smoke else min(100, args.seconds / 5)
    pairs = 1 if args.smoke else 24
    interval = 3000 if args.smoke else INTERVAL
    next_validation = interval
    max_updates = 2 if args.smoke else None

    def log(kind, **data):
        row = dict(event=kind, elapsed_seconds=clock.elapsed(), ticks=ticks, update=update,
                   curriculum=STAGES[stage], **data)
        line = json.dumps(row, sort_keys=True)
        with (output / "progress.jsonl").open("a") as stream:
            stream.write(line + "\n")
        print(line, flush=True)

    def save(name, optimizer=None):
        path = output / (name + ".pt")
        temporary = path.with_suffix(".tmp")
        state = dict(policy=policy.state_dict(), ticks=ticks, update=update, stage=STAGES[stage],
                     seed=args.seed, heads=HEADS, features=FEATURES)
        if optimizer is not None:
            state.update(optimizer=optimizer.state_dict(), torch_rng=torch.get_rng_state(),
                         policy_rng=generator.get_state(), scenario_rng=rng.getstate())
        torch.save(state, temporary)
        temporary.replace(path)

    def assess(label, style, start, n, *, high=False, final=False):
        reports, raw = [], {}
        for mode in ("greedy", "sampled"):
            started = perf_counter()
            profile = defaultdict(float)
            collector = Collector(policy, args.batch, torch.Generator().manual_seed(args.seed + start),
                                  profile, clock.check if final else lambda: clock.check(reserve),
                                  sampled=mode == "sampled")
            matches = collector.collect(jobs_for(style, start, n, high=high))
            report = summary(matches)
            reports.append(report)
            raw[mode] = [match.result() for match in matches]
            log(label, benchmark=style, mode=mode, seed_start=start, max_rtt_ms=150 if high else 75,
                evaluation_seconds=round(perf_counter() - started, 3), **report)
        if final:
            (output / f"held-out-{style.lower()}-{150 if high else 75}.json").write_text(json.dumps(raw) + "\n")
        return reports

    manifest = dict(commit=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
                    python=platform.python_version(), torch=str(torch.__version__), seed=args.seed,
                    hard_wall_seconds=args.seconds, batch=args.batch, stages=STAGES, gates=GATES,
                    gamma=GAMMA, gae=GAE, entropy_weight=ENTROPY, max_ticks=360, lr=LR,
                    rollout_decisions=ROLLOUT, validation_pairs=pairs, dev_seeds=DEV,
                    held_out_seeds=HOLDOUT, stagnation_checks=STAGNATION, min_progress=.025,
                    aim_warm_start=not args.no_aim_warm_start, smoke=args.smoke,
                    head_names=HEAD_NAMES, head_sizes=HEADS, yaw_counts=YAW, pitch_counts=PITCH)
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    log("start", budget_seconds=args.seconds, holdout_reserve_seconds=reserve, batch=args.batch)
    optimizer = torch.optim.Adam(policy.parameters(), lr=LR, eps=1e-5)
    save("initial")
    stop = "wall budget"
    try:
        assess("initial", "Passive", DEV, pairs)
        assess("initial", "Easy", DEV + 3000, pairs)
        if not args.no_aim_warm_start:
            started = perf_counter()
            warm_aim(policy, args.seed, lambda: clock.check(reserve), samples=128 if args.smoke else 3072)
            save("aim-bootstrap")
            log("aim_bootstrap", seconds=round(perf_counter() - started, 3))
        save("latest", optimizer)
        while max_updates is None or update < max_updates:
            check = lambda: clock.check(reserve)
            check()
            profile = defaultdict(float)
            started = perf_counter()
            collector = Collector(policy, args.batch, generator, profile, check, training=True, sampled=True)
            training = []
            while profile["decisions"] < (256 if args.smoke else ROLLOUT):
                jobs = []
                for _ in range(args.batch):
                    styles = STAGES[:stage] if stage and rng.random() < .2 else (STAGES[stage],)
                    jobs.append((TRAIN + rng.randrange(1 << 52), rng.randrange(2), rng.choice(styles), 75,
                                 dict(half_separation=(1.3, 3), yaw_offset=40)))
                training.extend(collector.collect(jobs))
            audit = defaultdict(list)
            optimize_at = perf_counter()
            optimize(policy, optimizer, [match.trajectory for match in training], audit=audit,
                     gamma=GAMMA, gae_lambda=GAE, entropy_weight=ENTROPY)
            profile["ppo_seconds"] = perf_counter() - optimize_at
            update += 1
            step_count = sum(match.ticks for match in training)
            ticks += step_count
            seen_matches += len(training)
            seconds = perf_counter() - started
            metrics = summary(training)
            log("update", training_seconds=round(seconds, 4), ticks_per_second=round(step_count / seconds, 1),
                profile=dict(profile), ppo={key: mean(values) for key, values in audit.items()}, **metrics)
            if ticks < next_validation and (not args.smoke or update != max_updates):
                continue
            save("latest", optimizer)
            style = STAGES[stage]
            reports = assess("development", style, DEV + stage * 1000, pairs)
            passed, quality = score(reports, GATES[stage])
            if quality > best or passed:
                best = quality
                save(f"best-{style.lower()}", optimizer)
            if quality > meaningful_best + .025:
                meaningful_best, stagnant = quality, 0
            else:
                stagnant += 1
            log("gate", passed=passed, quality=quality, stagnant=stagnant,
                win_floor=GATES[stage][0], timeout_ceiling=GATES[stage][1])
            next_validation = ticks + interval
            if args.smoke:
                stop = "smoke complete"
                break
            if passed:
                if stage == len(STAGES) - 1:
                    stop = "Easy development gate passed"
                    break
                if stage > 0:
                    for i, previous in enumerate(STAGES[:stage]):
                        assess("retention", previous, DEV + i * 1000, 8)
                stage += 1
                log("promoted")
                best, meaningful_best, stagnant = -float("inf"), -float("inf"), 0
            elif stagnant >= STAGNATION:
                stop = f"{style} plateau: {STAGNATION} checks without meaningful improvement"
                break
    except Deadline:
        pass

    save("last-update", optimizer)
    best_file = output / f"best-{STAGES[stage].lower()}.pt"
    selected = torch.load(best_file if best_file.exists() else output / "last-update.pt", weights_only=True)
    policy.load_state_dict(selected["policy"])
    torch.save({key: selected[key] for key in ("policy", "ticks", "update", "stage", "seed", "heads", "features")},
               output / "selected.pt")
    log("training_stopped", reason=stop, episodes=seen_matches, selected_ticks=selected["ticks"],
        selected_from=best_file.name if best_file.exists() else "last-update")
    easy_pass = False
    try:
        n = 1 if args.smoke else 48
        final = assess("held_out", "Easy", HOLDOUT + 3000, n, final=True)
        easy_pass = score(final, GATES[-1])[0] and stop == "Easy development gate passed"
        for i, style in enumerate((*STAGES[:3], "Counterstep", "Easy")):
            assess("held_out", style, HOLDOUT + 4000 + i * 1000, 1 if args.smoke else 16,
                   high=style == "Easy", final=True)
    except Deadline:
        log("held_out_budget_exhausted")
    log("complete", reason=stop, easy_gate=easy_pass, medium_training=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--seconds", type=int, default=1800)
    parser.add_argument("--seed", type=int, default=174)
    parser.add_argument("--batch", type=int, default=BATCH)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--no-aim-warm-start", action="store_true")
    args = parser.parse_args()
    if not 15 <= args.seconds <= 1800 or not 1 <= args.batch <= 32:
        parser.error("seconds must be 15–1800 and batch must be 1–32")
    run(args)


if __name__ == "__main__":
    main()
