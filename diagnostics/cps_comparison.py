"""Matched offline CPS intervention using the supplied independent evaluation suite."""

import argparse
from dataclasses import replace
from functools import lru_cache
import json
from multiprocessing import get_context
from pathlib import Path
import sys

CAPS = (8, 12, 20, 30)
RIVALS = ("script:Max", "script:Fixed", "script:HumanReentry", "bot:tuned-strong",
          "bot:spacer-strong", "bot:blocker-strong")


def initialize(suite_path):
    sys.path.insert(0, suite_path)
    import torch
    torch.set_num_threads(1)


@lru_cache
def capped_actor(path, cap):
    from copy import deepcopy
    from arena import load_v2
    actor = deepcopy(load_v2(path))
    actor.spec = replace(actor.spec, clicks_per_second=cap)
    return actor


def play(job):
    import arena

    path, cap, rival, scene, swap, sampled = job
    original = arena.controller

    def controller(spec, seed, *, sampled):
        if spec == "subject":
            return arena.LearnedV2(capped_actor(path, cap), seed, sampled)
        return original(spec, seed, sampled=sampled)

    arena.controller = controller
    try:
        result = arena.fight("subject", rival, scene, swap, sampled=sampled)
    finally:
        arena.controller = original
    return dict(result, a=path, cap=cap, sampled=sampled)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("checkpoints", nargs="+", type=Path)
    parser.add_argument("--scenes", type=int, default=12)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    suite_path = str(args.suite.resolve())
    sys.path.insert(0, suite_path)
    import arena

    scenarios = arena.scenes(args.scenes, seconds=60, bank=41)
    jobs = [(str(path), cap, rival, scene, swap, sampled)
            for path in args.checkpoints for cap in CAPS for rival in RIVALS
            for scene in scenarios for swap in (False, True) for sampled in (True, False)]
    with args.output.open("x") as out, get_context("spawn").Pool(
            args.workers, initializer=initialize, initargs=(suite_path,)) as pool:
        for row in pool.imap_unordered(play, jobs, chunksize=2):
            print(json.dumps(row), file=out, flush=True)


if __name__ == "__main__":
    main()
