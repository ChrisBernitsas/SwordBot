"""Run a bounded, paired comparison of the mixed curriculum's two rewards."""

import argparse
from dataclasses import dataclass
from functools import partial
from itertools import product
import json
from math import isclose
from pathlib import Path
from random import Random
from signal import SIGALRM, alarm, signal
from statistics import mean
from time import monotonic

import torch

from learning.bedwars_mixed import (
    ARMOR_CROSS, DEV_SEED_BASE, HISTORICAL, MixedJob, POTENTIAL_SCALE, REWARD_GAMMA, RTT_RANGES,
    evaluation_jobs, reference_paths, training_jobs,
)
from learning.bedwars_rollout import COHORT_SIZE, Rollouts, load_snapshot, mixed_reference_snapshots, policy_snapshot
from learning.bedwars_train import LR, transplant
from learning.pilot import GAE, optimize

SEEDS = (8403, 21037)
REWARDS = {"A": 0., "B": POTENTIAL_SCALE}
CHECKPOINT_INTERVAL = 20


class Deadline(Exception):
    pass


def expired(*_):
    raise Deadline


def development_jobs():
    yield from evaluation_jobs(final=False)
    # Historical opponents supplement the crossed scripted panel with two mirrored
    # reps per band and opponent. Independent of training and final promotion.
    cells = product(HISTORICAL, ("close", "approach", "long"), range(2))
    for i, (rival, band, _) in enumerate(cells):
        for side in (0, 1):
            yield MixedJob(DEV_SEED_BASE + 20_000 + i, side, rival, "development", band,
                           ARMOR_CROSS[i % 4], RTT_RANGES[(i + i // 4) % 4], 60)


def metrics(rows):
    return dict(bouts=len(rows), win_rate=mean(r["win"] for r in rows),
                timeout_rate=mean(r["timeout"] for r in rows), reward=mean(r["reward"] for r in rows),
                mean_ticks=mean(r["ticks"] for r in rows), mean_damage_margin=mean(
                    r["dealt"] - r["received"] for r in rows))


def assert_return(row, rewards=()):
    expected = 1. if row["win"] else -1.
    if not isclose(row["reward"], expected, abs_tol=1e-9):
        raise AssertionError(f"Episode return differs from terminal objective for {row}")
    if rewards and not isclose(sum(rewards), expected, abs_tol=1e-9):
        raise AssertionError(f"PPO reward differs from terminal objective for {row}")


@dataclass
class Arm:
    name: str
    seed: int
    scale: float
    model: object
    optimizer: object
    rng: Random
    updates: int = 0

    @property
    def label(self):
        return f"{self.name}-{self.seed}"

    def save(self, directory, temperatures, **metadata):
        path = directory / f"{self.label}-{self.updates:04d}.pt"
        if path.exists():
            return
        temporary = path.with_suffix(".pending")
        state = dict(policy=self.model.state_dict(), optimizer=self.optimizer.state_dict(),
                     temperatures=temperatures, rng=self.rng.getstate(), updates=self.updates,
                     seed=self.seed, reward=self.name, gamma=REWARD_GAMMA, potential_scale=self.scale)
        state.update(metadata)
        torch.save(state, temporary)
        temporary.replace(path)


def train_update(arm, pool, temperatures, cohorts, check, stream, *, planner=None, archived=None, retention=None):
    snapshot = policy_snapshot(arm.model, temperatures)
    if planner is None:
        planner = partial(training_jobs, count=COHORT_SIZE, potential_scale=arm.scale)
    bouts, _ = pool.collect(snapshot, arm.rng, planner, None, check, cohorts=cohorts, archived=archived)
    rows = [match.result() for match in bouts]
    for episode, row in zip(bouts, rows, strict=True):
        assert_return(row, [decision.reward for decision in episode.trajectory])
    if retention is not None:
        retention = retention(rows)
    with torch.random.fork_rng(devices=[]):
        torch.manual_seed(arm.seed * 1_000_003 + arm.updates)
        optimize(arm.model, arm.optimizer, [b.trajectory for b in bouts], gamma=REWARD_GAMMA,
                 gae_lambda=GAE, entropy_weight=.004, retention=retention)
    arm.updates += 1
    for row in rows:
        stream.write(json.dumps(dict(row, arm=arm.label, update=arm.updates)) + "\n")
    return rows


def evaluate(pool, directory, snapshot, label, jobs, check):
    with (directory / "evaluation.jsonl").open("a") as stream:
        for sampled in (False, True):
            mode = "sampled" if sampled else "greedy"
            rows = []
            for row in pool.evaluate(snapshot, jobs, sampled, check):
                assert_return(row)
                rows.append(row)
                stream.write(json.dumps(dict(row, policy=label, mode=mode)) + "\n")
            print(json.dumps(dict(event="evaluation", policy=label, mode=mode, **metrics(rows))), flush=True)


def run(args):
    start = monotonic()
    deadline = start + args.seconds

    def check():
        if monotonic() >= deadline - 8:
            raise Deadline

    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    torch.manual_seed(0)
    args.output.mkdir(parents=True, exist_ok=False)
    legacy_path, _ = reference_paths()
    v3 = torch.load(legacy_path, weights_only=True, map_location="cpu")
    old, initial = transplant(v3)
    temperatures = (*v3["temperatures"], 1., 1.)
    initial_snapshot = policy_snapshot(initial, temperatures)
    torch.save(dict(policy=initial.state_dict(), temperatures=temperatures), args.output / "initial.pt")
    jobs = tuple(development_jobs())
    manifest = dict(seeds=SEEDS, rewards=REWARDS, init=str(legacy_path), profile="current",
                    max_updates=args.updates, cohorts=args.cohorts, rollouts=args.workers,
                    wall_limit_seconds=args.seconds, dev_bouts_per_mode=len(jobs), final_holdout=False,
                    distillation=False, gamma=REWARD_GAMMA, gae=GAE, entropy=.004, lr=LR)
    (args.output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps(dict(event="start", **manifest)), flush=True)

    arms = []
    for seed, (name, scale) in product(SEEDS, REWARDS.items()):
        model = load_snapshot(initial_snapshot).requires_grad_(True)
        arms.append(Arm(name, seed, scale, model, torch.optim.Adam(model.parameters(), lr=LR), Random(seed)))
    pool = Rollouts(args.workers, mixed_reference_snapshots())
    matched = 0
    try:
        before = monotonic()
        evaluate(pool, args.output, policy_snapshot(old, v3["temperatures"]), "FrozenV3", jobs, check)
        evaluate(pool, args.output, initial_snapshot, "Initial", jobs, check)
        eval_reserve = max(75., 2.6 * (monotonic() - before) + 20)
        train_seconds = []
        with (args.output / "training.jsonl").open("w", buffering=1) as stream:
            for update in range(1, args.updates + 1):
                if monotonic() + eval_reserve + max(train_seconds[-5:], default=10) >= deadline:
                    break
                update_start = monotonic()
                for a, b in zip(arms[::2], arms[1::2], strict=True):
                    a_rows = train_update(a, pool, temperatures, args.cohorts, check, stream)
                    b_rows = train_update(b, pool, temperatures, args.cohorts, check, stream)
                    keys = ("seed", "side", "style", "band", "armor", "rtt", "starting_health")

                    def conditions(rows):
                        return sorted(tuple(row[key] for key in keys) for row in rows)

                    if len(a_rows) != args.cohorts * COHORT_SIZE or conditions(a_rows) != conditions(b_rows):
                        raise AssertionError("Matched arms received different scenarios")
                matched = update
                train_seconds.append(monotonic() - update_start)
                if update % CHECKPOINT_INTERVAL == 0:
                    for arm in arms:
                        arm.save(args.output, temperatures)
                    print(json.dumps(dict(event="checkpoint", matched_updates=matched,
                                          seconds=round(monotonic() - start, 2))), flush=True)
        for arm in arms:
            arm.save(args.output, temperatures)
        for arm in arms:
            evaluate(pool, args.output, policy_snapshot(arm.model, temperatures), arm.label, jobs, check)
    except Deadline:
        print(json.dumps(dict(event="deadline", matched_updates=matched)), flush=True)
        return
    finally:
        pool.close()
    print(json.dumps(dict(event="done", matched_updates=matched, seconds=round(monotonic() - start, 2))), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--updates", type=int, default=100)
    parser.add_argument("--cohorts", type=int, default=8)
    parser.add_argument("--seconds", type=int, default=900)
    args = parser.parse_args()
    if not 1 <= args.seconds <= 900 or min(args.updates, args.cohorts) < 1 or args.workers < 2:
        parser.error("Use a 1–900 second cap, a positive budget, and at least two workers.")
    signal(SIGALRM, expired)
    alarm(args.seconds)
    try:
        run(args)
    finally:
        alarm(0)


if __name__ == "__main__":
    main()
