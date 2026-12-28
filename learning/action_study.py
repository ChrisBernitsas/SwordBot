"""Matched offline factorial comparison of locomotion representation and network."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from random import Random
from statistics import mean
import subprocess
from time import perf_counter

import torch
from torch import nn

from learning.action_space import JOINT_TRAVEL, Travel
from learning.curriculum import Collector, Clock, ENTROPY, GAE, GAMMA, jobs_for, summary, warm_aim
from learning.curriculum_env import GATES, HEADS, PITCH, YAW, bearing
from learning.pilot import LR, Policy, optimize

MIXES = (
    ("Passive", "Passive", "Limited"),
    ("Passive", "Limited", "Limited", "Retaliation", "Retaliation"),
    ("Limited", "Retaliation", "Retaliation", "Retaliation"),
)
EVAL = ("Passive", "Limited", "Retaliation", "Easy", "Counterstep")
DEV, HOLDOUT = 114_500_000, 114_600_000
TRAIN = 1 << 55
SIZE = 38
JOINT = (len(YAW), len(PITCH), 18, 2, 2, 2)
EXTRA_IDLE = (0.,) * 8


class FeedForward(nn.Module):
    def __init__(self, heads, *, temperatures=None, input_features=SIZE):
        super().__init__()
        self.heads = heads
        self.encoder = nn.Sequential(nn.Linear(input_features, 72), nn.Tanh(), nn.Linear(72, 64), nn.Tanh())
        self.logits = nn.Linear(64, sum(heads))
        self.value = nn.Linear(64, 1)
        scales = None
        if temperatures is not None:
            if len(temperatures) != len(heads) or any(not 0 < t < float("inf") for t in temperatures):
                raise ValueError("each action head requires a finite positive temperature")
            scales = torch.tensor([1 / t for size, t in zip(heads, temperatures) for _ in range(size)])
        self.register_buffer("head_scales", scales, persistent=False)

    def forward(self, features, hidden):
        state = self.encoder(features)
        logits = self.logits(state)
        if self.head_scales is not None:
            logits = logits * self.head_scales
        return logits, self.value(state).squeeze(-1), hidden


class StudyCollector(Collector):
    def __init__(self, policy, generator, check, joint, *, training=False, sampled=False):
        super().__init__(policy, 6, generator, defaultdict(float), check, training=training, sampled=sampled)
        self.joint = joint
        self.head_sizes = policy.heads
        self.behavior = Counter()

    def encode(self, match, observation):
        if not hasattr(match, "travel"):
            match.travel = Travel()
            match.previous_controls = EXTRA_IDLE[:7]
        values = super().encode(match, observation)
        self.behavior.update(grounded=int(observation.own.movement.on_ground),
                             near=int(bearing(observation)[3] <= 3.4))
        older, match.previous_controls = match.previous_controls, values[-7:]
        return values + older + (match.travel.remaining / 2,)

    def decide(self, heads, observations, hidden, updated, active):
        if not self.joint:
            return super().decide(heads, observations, hidden, updated, active)
        free = [match.travel.remaining == 0 for match, _ in active]
        masks = [(True, True, ready, True, True, True) for ready in free]
        if not self.sampled:
            choices, probs = self.choose(heads, observations, hidden, updated)
            return choices, probs, masks
        log = [head.log_softmax(-1) for head in heads]
        picks = [torch.multinomial(head.exp(), 1, generator=self.generator) for head in log]
        terms = torch.cat([head.gather(1, index) for head, index in zip(log, picks)], dim=1)
        return torch.cat(picks, dim=1).tolist(), (terms * torch.tensor(masks)).sum(1).tolist(), masks

    def execute(self, match, observation, picked):
        if self.joint:
            yaw, pitch, command, jump, sprint, tap = picked
            if match.travel.remaining == 0:
                self.behavior.update(travel_choices=1, long_choices=command % 2)
            forward, strafe = match.travel.apply(command)
            action = (yaw, pitch, forward, strafe, jump, sprint, tap)
        else:
            action = tuple(picked)
        self.behavior.update(jump_grounded=int(action[4] and observation.own.movement.on_ground),
                             jump_near_hurt=int(action[4] and observation.own.hurt_time >= 8),
                             release_forward=int(match.features.last_action[2] == 1 and action[2] != 1))
        return action


def run(args):
    root = args.output.resolve()
    if not root.is_relative_to(Path("out").resolve()):
        raise ValueError("use an output under out/")
    root.mkdir()
    clock = Clock(args.seconds)
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    torch.manual_seed(args.seed)
    joint = args.movement == "joint"
    heads = JOINT if joint else HEADS
    policy = (FeedForward(heads) if args.network == "mlp" else Policy(SIZE, heads, scripted_prior=False))
    optimizer = torch.optim.Adam(policy.parameters(), lr=LR, eps=1e-5)
    sampler = torch.Generator().manual_seed(args.seed + 68)
    rng = Random(args.seed)
    ticks = 0
    update = 0
    best = -float("inf")
    (root / "manifest.json").write_text(json.dumps(dict(
        seed=args.seed, movement=args.movement, network=args.network, ticks_per_stage=args.ticks,
        seconds=args.seconds, parameters=sum(p.numel() for p in policy.parameters()), mixes=MIXES,
        commit=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
    ), indent=2))

    def log(event, **values):
        with (root / "progress.jsonl").open("a") as stream:
            stream.write(json.dumps(dict(event=event, ticks=ticks, update=update,
                                         elapsed=clock.elapsed(), **values)) + "\n")

    def save(name):
        torch.save(dict(policy=policy.state_dict(), optimizer=optimizer.state_dict(),
                        ticks=ticks, update=update, sampler=sampler.get_state(), rng=rng.getstate(),
                        torch_rng=torch.get_rng_state()), root / name)

    def evaluate(label, styles, base, pairs):
        results = {}
        for style in styles:
            for sampled in (False, True):
                mode = "sampled" if sampled else "greedy"
                seed = base + EVAL.index(style) * 1000
                collector = StudyCollector(policy, torch.Generator().manual_seed(seed + args.seed), clock.check,
                                           joint, sampled=sampled)
                matches = collector.collect(jobs_for(style, seed, pairs))
                report = summary(matches)
                results[style, mode] = report
                log(label, style=style, mode=mode, behavior=collector.behavior, **report)
                if label == "held_out":
                    (root / f"{style.lower()}-{mode}.json").write_text(json.dumps([m.result() for m in matches]))
        return results

    warm_aim(policy, args.seed, clock.check, samples=128 if args.smoke else 3072, extra_features=EXTRA_IDLE)
    save("warm.pt")
    evaluate("initial", ("Retaliation",), DEV, 1 if args.smoke else 6)
    for i, styles in enumerate(MIXES):
        rng.seed(args.seed + i * 1_000_003)
        target = ticks + args.ticks
        while ticks < target:
            clock.check(30)
            started = perf_counter()
            collector = StudyCollector(policy, sampler, clock.check, joint, training=True, sampled=True)
            matches = []
            steps = 0
            while steps < min(target - ticks, 5600):
                jobs = [(TRAIN + rng.randrange(1 << 50), rng.randrange(2), rng.choice(styles), 75,
                         dict(half_separation=(1.3, 3), yaw_offset=40)) for _ in range(6)]
                cohort = collector.collect(jobs)
                steps += sum(m.ticks for m in cohort)
                matches.extend(cohort)
            audit = defaultdict(list)
            optimize(policy, optimizer, [m.trajectory for m in matches], audit=audit,
                     gamma=GAMMA, gae_lambda=GAE, entropy_weight=ENTROPY)
            ticks += steps
            update += 1
            log("update", stage=i, throughput=steps / (perf_counter() - started),
                behavior=collector.behavior, ppo={k: mean(v) for k, v in audit.items()}, **summary(matches))
        save(f"stage-{i}.pt")
        reports = evaluate("development", EVAL[:4], DEV, 1 if args.smoke else 8)
        quality = mean(min(reports[style, mode]["win_rate"] - .35 * reports[style, mode]["timeout_rate"]
                           + .15 * (reports[style, mode]["dealt"] - reports[style, mode]["received"]) / 20
                           for mode in ("greedy", "sampled")) for style in ("Limited", "Retaliation", "Easy"))
        if quality > best:
            best = quality
            save("selected.pt")
        log("selection", stage=i, quality=quality, best=best)
    selected = torch.load(root / "selected.pt", weights_only=True)
    policy.load_state_dict(selected["policy"])
    reports = evaluate("held_out", EVAL, HOLDOUT, 1 if args.smoke else 16)
    gate = {style: all(reports[style, mode]["win_rate"] >= floor and reports[style, mode]["timeout_rate"] <= limit
                       for mode in ("greedy", "sampled"))
            for style, (floor, limit) in zip(EVAL, GATES)}
    log("complete", selected_ticks=selected["ticks"], gates=gate)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--movement", choices=("independent", "joint"), required=True)
    parser.add_argument("--network", choices=("gru", "mlp"), required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--ticks", type=int, default=65_000, help="training ticks per stage, plus the last cohort")
    parser.add_argument("--seconds", type=int, default=540)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    if not 100 <= args.ticks <= 100_000 or not 60 <= args.seconds <= 900:
        parser.error("bounded study requires 100–100000 ticks per stage and 60–900 seconds")
    run(args)


if __name__ == "__main__":
    main()
