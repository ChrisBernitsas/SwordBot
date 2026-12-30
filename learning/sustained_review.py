"""Independent crossed evaluation of sustained V2 snapshots against fixed rivals."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from itertools import product
import json
from multiprocessing import get_context
from pathlib import Path
from random import Random

import torch

from learning.bedwars_mixed import ARMOR_CROSS, DISTANCE_BANDS, MixedJob, RTT_RANGES
from learning.human_reentry import TunedSpacer
from learning.nextgen_pilot import references, state_bytes
from learning.nextgen_rollout import Actor, Game, play_cohort
from learning import sustained_v2

RIVALS = ("B-73907", "FrozenV3", "FrozenV4", "FrozenApproach", "Max", "Fixed",
          "Spacing", "HumanReentry", "TunedReentry")
SEED = 951_710_000


def jobs(rival):
    return [MixedJob(SEED + i, seat, rival, "sustained-review", band, armor, rtt, yaw,
                     tick_limit=300)
            for i, (band, armor, rtt) in enumerate(product(DISTANCE_BANDS, ARMOR_CROSS, RTT_RANGES))
            for yaw in (Random(SEED + i).choice((25, 60, 100)),) for seat in (0, 1)]


def worker(task):
    label, weights, sampled, batch = task
    actor = Actor("A", sustained_v2.BASELINE).eval() if weights is None else sustained_v2.hydrate(weights)
    rival = batch[0].rival
    games = [Game(replace(job, rival="Passive") if rival == "TunedReentry" else job,
                  actor, sustained_v2.FROZEN, sampled=sampled) for job in batch]
    if rival == "TunedReentry":
        for game, job in zip(games, batch, strict=True):
            game.job = job
            game.rival = TunedSpacer(TUNING, job.seed, yaw_cap=65).act
    return label, rival, sampled, [bout.row for bout in play_cohort(games)]


def initialize(spec, snapshots):
    sustained_v2.initialize(spec, snapshots)
    global TUNING
    TUNING = json.loads(Path(__file__).with_name("reentry_tuned.json").read_text())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("checkpoints", nargs="+", type=Path)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    from learning.combat_space import CombatSpec

    spec = CombatSpec(3, 30, 10)
    models = {"B-73907": None}
    for path in args.checkpoints:
        saved = torch.load(path, map_location="cpu", weights_only=True)
        if saved["schema"] != spec.manifest():
            raise ValueError(f"Unexpected checkpoint schema in {path}")
        models[path.stem] = state_bytes(saved["actor"])
    tasks = [(label, weights, sampled, batch[i:i+12])
             for label, weights in models.items() for rival in RIVALS
             for sampled in (True, False) for batch in (jobs(rival),) for i in range(0, len(batch), 12)]
    with args.output.open("x") as output, ProcessPoolExecutor(
            args.workers, mp_context=get_context("spawn"), initializer=initialize,
            initargs=(spec, references())) as pool:
        for label, rival, sampled, rows in pool.map(worker, tasks):
            for row in rows:
                print(json.dumps(dict(checkpoint=label, mode="sampled" if sampled else "greedy",
                                      **row)), file=output)
            output.flush()


if __name__ == "__main__":
    main()
