"""Compare Bedwars rollout throughput and PPO wall time on fixed local seeds."""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
from random import Random
from time import perf_counter

import torch

from learning.bedwars_rollout import COHORT_SIZE, Rollouts, collect_legacy, policy_snapshot
from learning.bedwars_train import HASHES, LR, ROLLOUT, SEED, training_jobs, transplant
from learning.pilot import GAE, GAMMA, optimize

MIN_SPEEDUP = 2.0


def benchmark(checkpoint, workers, updates):
    torch.manual_seed(SEED)
    _, policy = transplant(checkpoint, "current")
    sampler = torch.Generator().manual_seed(SEED + 1)
    rng = Random(SEED)
    optimizer = torch.optim.Adam(policy.parameters(), lr=LR, eps=1e-5)
    temperatures = (*checkpoint["temperatures"], 1., 1.)
    rollouts = Rollouts(workers) if workers else None
    stages = defaultdict(float)
    outcomes = Counter()
    rollout_seconds = ppo_seconds = 0.
    ticks = 0

    def jobs_for(source):
        return training_jobs(source, COHORT_SIZE)

    def check():
        pass

    started = perf_counter()
    try:
        for _ in range(updates):
            start = perf_counter()
            if rollouts is None:
                episodes, profile = collect_legacy(policy, sampler, rng, jobs_for, ROLLOUT, check)
            else:
                episodes, profile = rollouts.collect(policy_snapshot(policy, temperatures), rng, jobs_for, ROLLOUT, check)
            rollout_seconds += perf_counter() - start
            for key, value in profile.items():
                stages[key] += value
            ticks += sum(episode.ticks for episode in episodes)
            outcomes.update("win" if e.result()["win"] else "timeout" if e.result()["timeout"] else "loss"
                            for e in episodes)
            start = perf_counter()
            optimize(policy, optimizer, [e.trajectory for e in episodes], gamma=GAMMA, gae_lambda=GAE, entropy_weight=.004)
            ppo_seconds += perf_counter() - start
    finally:
        if rollouts is not None:
            rollouts.close()
    total = perf_counter() - started
    digest = hashlib.sha256()
    for tensor in policy.state_dict().values():
        digest.update(bytes(tensor.detach().contiguous().view(torch.uint8).flatten().tolist()))
    return dict(workers=workers, updates=updates, ticks=ticks, outcomes=outcomes, policy_sha256=digest.hexdigest(),
                ticks_per_wall_second=round(ticks / total), rollout_seconds=round(rollout_seconds, 3),
                ppo_seconds=round(ppo_seconds, 3), total_seconds=round(total, 6),
                accepted_cohort_profile={k: round(v, 4) for k, v in stages.items()})


def recommendation(results, run_confirmation):
    def fingerprint(row):
        return row["ticks"], row["outcomes"], row["policy_sha256"]

    def speedup(candidate, baseline):
        return (candidate["ticks"] / candidate["total_seconds"]) / (baseline["ticks"] / baseline["total_seconds"])

    serial = results[0]
    reference = fingerprint(results[1])
    rejected = {}
    candidates = []
    for count, row in sorted(results.items()):
        if count < 2:
            continue
        if fingerprint(row) != reference:
            rejected[count] = "rollout_or_policy_mismatch"
        elif speedup(row, serial) < MIN_SPEEDUP:
            rejected[count] = "below_2x"
        else:
            candidates.append((speedup(row, serial), count))
    verdict = dict(recommended_workers=0, min_speedup=MIN_SPEEDUP, rejected=rejected)
    if not candidates:
        return verdict

    serial_confirmation = run_confirmation(0)
    if fingerprint(serial_confirmation) != fingerprint(serial):
        return dict(verdict, reason="serial_confirmation_mismatch")
    for first_speedup, count in sorted(candidates, key=lambda entry: (-entry[0], entry[1])):
        confirmation = run_confirmation(count)
        confirmed_speedup = speedup(confirmation, serial_confirmation)
        if fingerprint(confirmation) != reference:
            rejected[count] = "confirmation_mismatch"
        elif confirmed_speedup < MIN_SPEEDUP:
            rejected[count] = "confirmation_below_2x"
        else:
            return dict(verdict, recommended_workers=count, speedup=first_speedup,
                        confirmed_speedup=confirmed_speedup)
    return verdict


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--v3", type=Path, required=True, help="read-only path to the frozen V3 checkpoint")
    parser.add_argument("--workers", type=int, nargs="+", default=[0, 1, 2, 4],
                        help="0 uses the legacy sampler, 1 uses per-duel serial, 2–8 use spawned workers")
    parser.add_argument("--updates", type=int, default=8)
    parser.add_argument("--recommend", action="store_true",
                        help="require parity with one worker and confirm at least 2x over legacy serial")
    args = parser.parse_args()
    if args.updates < 1 or any(not 0 <= count <= 8 for count in args.workers):
        parser.error("choose at least one update and 0–8 workers")
    if args.recommend and (not {0, 1}.issubset(args.workers) or max(args.workers) < 2
                           or len(set(args.workers)) != len(args.workers)):
        parser.error("--recommend needs distinct counts including 0, 1 and a multiprocessing count")
    if hashlib.sha256(args.v3.read_bytes()).hexdigest() != HASHES["v3"]:
        parser.error("the checkpoint does not match frozen V3")
    checkpoint = torch.load(args.v3, weights_only=True, map_location="cpu")
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    def run(workers, phase):
        row = benchmark(checkpoint, workers, args.updates)
        print(json.dumps(dict(phase=phase, **row)), flush=True)
        return row

    results = {workers: run(workers, "screen") for workers in args.workers}
    if args.recommend:
        verdict = recommendation(results, lambda workers: run(workers, "confirmation"))
        print(json.dumps(dict(phase="recommendation", **verdict)), flush=True)


if __name__ == "__main__":
    main()
