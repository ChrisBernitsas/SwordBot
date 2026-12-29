"""Checkpoint-only crossed scenarios and reciprocal learned-policy duels."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from itertools import product
import json
from multiprocessing import get_context
from pathlib import Path
from random import Random
from time import monotonic

import torch

from learning.bedwars_mixed import ARMOR_CROSS, DISTANCE_BANDS, MixedJob, RTT_RANGES
from learning.nextgen_pilot import ARMS, EVAL, collect, direct_jobs, initialize, metrics, references, state_bytes


def panel(replicas=2):
    factors = tuple(product(DISTANCE_BANDS, ARMOR_CROSS, RTT_RANGES, range(replicas)))
    rivals = [EVAL[i % len(EVAL)] for i in range(len(factors))]
    Random(761130).shuffle(rivals)
    for i, ((band, kit, rtt, _), rival) in enumerate(zip(factors, rivals, strict=True)):
        for seat in (0, 1):
            yield MixedJob(410_530_000+i, seat, rival, "cross", band, kit, rtt, (25, 60, 100)[i % 3])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--seconds", type=int, default=240)
    args = p.parse_args()
    begin = monotonic()
    limit = begin + args.seconds
    torch.set_num_threads(1)
    with (args.folder / "progress.jsonl").open() as stream:
        end = next(r for r in reversed([json.loads(line) for line in stream]) if r["kind"] == "finished")
    tick = end["common_ticks"]
    config = json.loads((args.folder / "config.json").read_text())
    seeds = config["seeds"]
    weights = {("A", seed): None for seed in seeds}
    for arm in ARMS:
        for seed in seeds:
            cp = torch.load(args.folder / f"{arm}-{seed}-{tick:07d}.pt", map_location="cpu", weights_only=True)
            weights[arm, seed] = state_bytes(cp["actor"])
    jobs = tuple(panel())
    # Swap both roles and actor seats. The underlying role's kit, latency,
    # location, and sampling stream stay paired when the actor changes.
    primary = tuple(j for j in direct_jobs(416_940_000, 32) if j.side == (j.seed & 1))
    reversed_roles = tuple(replace(j, side=1-j.side) for j in primary)
    with (args.folder / "crossed-evaluation.jsonl").open("x", buffering=1) as out, \
         ProcessPoolExecutor(args.workers, mp_context=get_context("spawn"), initializer=initialize,
                             initargs=(references(),)) as pool:
        def emit(label, arm, seed, check, sampled, rival=None):
            if monotonic() >= limit - 10:
                return False
            a = collect(pool, arm, weights[arm, seed], check, sampled=sampled, rival=rival)
            if label == "reciprocal":
                a.extend(collect(pool, arm, weights[arm, seed], reversed_roles, sampled=sampled,
                                 rival=rival, swap_roles=True))
            rows = [b.row for b in a]
            event = dict(label=label, arm=arm, seed=seed, ticks=0 if arm == "A" else tick,
                         mode="sampled" if sampled else "greedy", rival_arm=rival[0] if rival else None,
                         result=metrics(rows))
            print(json.dumps(dict(**event, rows=rows)), file=out, flush=True)
            print(json.dumps(event), flush=True)
            return True

        for sampled in (True, False):
            emit("crossed", "A", seeds[0], jobs, sampled)
            emit("reciprocal", "A", seeds[0], primary, sampled, ("A", None))
            for seed in seeds:
                for a in ARMS:
                    emit("crossed", a, seed, jobs, sampled)
                for a, b in (("B", "A"), ("C", "A"), ("B", "C"), ("D", "A")):
                    emit("reciprocal", a, seed, primary, sampled, (b, weights[b, seed]))
        print(f"Crossed evaluation wall seconds: {monotonic()-begin:.2f}", flush=True)


if __name__ == "__main__":
    main()
