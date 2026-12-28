"""Frozen quarter-rate league evaluation and action coordination diagnostics."""

import argparse
from dataclasses import replace
import hashlib
from itertools import product
import json
from pathlib import Path

import torch

from learning.action_study import FeedForward
from learning.bedwars_evolving_league import checkpoint_catalog
from learning.bedwars_league import WORKERS
from learning.bedwars_league_equipment import verified_snapshot
from learning.bedwars_mixed import ARMOR_CROSS, DISTANCE_BANDS, FINAL_SEED_BASE, MixedJob, RTT_RANGES
from learning.bedwars_reward_study import assert_return, metrics
from learning.bedwars_rollout import CURRENT, Rollouts, policy_snapshot
from learning.bedwars_train import FEATURES, SIZES
from learning.league_actor_lr import COOL, tempered

REFERENCE = ("B-73907", "FrozenV3", "FrozenApproach")
CANDIDATES = ("Dquarter-55261", "Dquarter-59473")
SOURCE = Path("out/league-actor-lr-v1")
BASE = FINAL_SEED_BASE - 500_000
MODES = ("sampled", "cool", "greedy", "greedy-vs-sampled")


def direct_bank():
    for i, (band, armor, rtt, repeat) in enumerate(product(DISTANCE_BANDS, ARMOR_CROSS, RTT_RANGES, range(4))):
        for seat in (0, 1):
            yield MixedJob(BASE + i, seat, CURRENT, "direct", band, armor, rtt,
                           (25, 70, 105)[(i + repeat) % 3], record_behavior=True)


def references():
    catalog = checkpoint_catalog()
    return {label: verified_snapshot(*catalog[label][:4]) for label in REFERENCE}


def actors():
    catalog = checkpoint_catalog()
    initial, digest, _, _, _ = catalog[REFERENCE[0]]
    sources = {REFERENCE[0]: (initial, digest), **{name: (SOURCE / f"{name}-0250.pt", None) for name in CANDIDATES}}
    for name, (path, expected) in sources.items():
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if expected is not None and actual != expected:
            raise ValueError(f"Unexpected hash for {path}")
        state = torch.load(path, map_location="cpu", weights_only=True)
        if name in CANDIDATES and (state["condition"] != "Dquarter" or state["updates"] != 250):
            raise ValueError(f"Unexpected quarter-rate checkpoint at {path}")
        temperatures = tuple(state["temperatures"])
        model = FeedForward(SIZES, input_features=FEATURES, temperatures=temperatures)
        model.load_state_dict(state["policy"])
        yield name, model, temperatures, actual


def run_direct(output, *, reverse=False):
    jobs = tuple(direct_bank())
    rivals = references()
    pool = Rollouts(WORKERS)
    try:
        with (output / ("reverse.jsonl" if reverse else "direct.jsonl")).open("x") as stream:
            for label, model, temperatures, digest in actors():
                for mode in (("sampled", "greedy") if reverse else MODES):
                    sampled = mode in ("sampled", "cool")
                    rival_sampled = mode != "greedy"
                    snapshot = policy_snapshot(model, tempered(temperatures, COOL) if mode == "cool" else temperatures)
                    panel = tuple(replace(j, rival_sampled=rival_sampled) for j in jobs)
                    for name, rival in rivals.items():
                        if reverse and label == name:
                            continue
                        learner, opponent = (rival, snapshot) if reverse else (snapshot, rival)
                        rows = list(pool.evaluate(learner, panel, sampled, lambda: None, rival_snapshot=opponent))
                        if len(rows) != len(panel):
                            raise AssertionError("incomplete matchup")
                        for row in rows:
                            assert_return(row)
                            stream.write(json.dumps(dict(row, policy=label, rival=name, mode=mode, sha256=digest, reversed=reverse)) + "\n")
                        stream.flush()
                        print(json.dumps(dict(policy=label, rival=name, mode=mode, reversed=reverse,
                                              **metrics(rows))), flush=True)
    finally:
        pool.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--reverse", action="store_true", help="Swap policy roles in the nominal and greedy matchups")
    args = parser.parse_args()
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    args.output.mkdir(parents=True, exist_ok=args.reverse)
    run_direct(args.output, reverse=args.reverse)


if __name__ == "__main__":
    main()
