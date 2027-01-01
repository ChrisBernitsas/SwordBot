"""Compare a completed Stage 0 pilot with its frozen initializers on a fresh development bank."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from itertools import product
import json
from multiprocessing import get_context
import os
from pathlib import Path

import torch

from learning import sustained_pursuit_audit, sustained_reentry_forks
from learning.bedwars_mixed import MixedJob
from learning.bedwars_rollout import load_snapshot
from learning.native_pool_league import load_actor
from learning.nextgen_pilot import references
from learning.nextgen_rollout import play_cohort
from learning.overnight_checkpoint_review import ReviewGame, scenario_cell
from physics.combat_rules import CombatRules

SEED = 205_247_400
RIVALS = ("A223", "B223", "P4", "HumanReentryLive")
MODES = ("sampled", "greedy")
CAPS = (12, 30)


def initialize(models, artifact_root, combat_rules):
    global ACTORS, FROZEN, RULES
    os.chdir(artifact_root)
    torch.set_num_threads(1)
    RULES = CombatRules(**combat_rules)
    ACTORS = {label: load_actor(path, None)[1] for label, path in models.items()}
    FROZEN = {key: load_snapshot(path) for key, path in references().items()}
    sustained_reentry_forks.ACTORS = ACTORS


def set_cap(actor, cap):
    actor.spec = replace(actor.spec, clicks_per_second=cap)


def fight(task):
    label, rival, mode, cap, pairs = task
    actor = ACTORS[label]
    other = ACTORS.get(rival)
    set_cap(actor, cap)
    if other is not None:
        set_cap(other, cap)
    games = [
        ReviewGame(MixedJob(SEED+i, seat, rival, "stage0-review", band, armor, rtt,
                            (25, 60, 100)[i % 3], tick_limit=600),
                   actor, FROZEN, other=other, sampled=mode == "sampled", combat_rules=RULES)
        for i in range(pairs) for band, armor, rtt in [scenario_cell(i)] for seat in (0, 1)
    ]
    return [dict(label=label, mode=mode, cap=cap, **bout.row) for bout in play_cohort(games)]


def chase(task):
    label, mode, cap, seed, side, style = task
    if label != "direct":
        set_cap(ACTORS[label], cap)
    result = sustained_pursuit_audit.play((label, mode, (seed, side, style, (45, 75)[seed % 2], 75)))
    return dict(result, cap=cap, seed=seed, side=side)


def read_rows(path):
    with path.open() as stream:
        return [json.loads(line) for line in stream]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--pairs", type=int, default=6)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    if min(args.pairs, args.workers) < 1:
        parser.error("use positive pairs and workers")
    run, out = args.run.resolve(), args.output.resolve()
    terminal = read_rows(run / "progress.jsonl")[-1]
    if terminal["kind"] != "finished":
        parser.error("expected a finished Stage 0 run")
    config = json.loads((run / "config.json").read_text())
    source = Path(config["artifact_root"]) / "out/resident-league-review-models"
    models = {key: str(source / f"{key}.pt") for key in ("A223", "B223")}
    if any(not Path(path).is_file() for path in models.values()):
        parser.error("missing preserved A223 or B223 evaluation reference")

    out.mkdir()
    for suffix, iteration in (("start", 0), ("end", terminal["iteration"])):
        bundle = torch.load(run / "archive" / f"round-{iteration:05d}.pt",
                            map_location="cpu", weights_only=True)
        for label, saved in zip("AB", bundle["lineages"], strict=True):
            path = out / f"{label}-{suffix}.pt"
            torch.save({k: saved[k] for k in ("actor", "schema", "terrain")}, path)
            models[path.stem] = str(path)
    labels = tuple(k for k in models if k not in RIVALS)
    (out / "plan.json").write_text(json.dumps(dict(models=models, seed=SEED, pairs=args.pairs,
                                                    rivals=RIVALS, caps=CAPS, modes=MODES), indent=2) + "\n")
    chasers = [("direct", "scripted", 30), *product(labels, MODES, (30,))]
    jobs = product(range(SEED+1000, SEED+1000+args.pairs), (0, 1), ("walk", "turn", "strafe", "slow", "sprint"))
    chase_jobs = tuple(jobs)
    with ProcessPoolExecutor(args.workers, mp_context=get_context("spawn"), initializer=initialize,
                             initargs=(models, config["artifact_root"], config["combat_profiles"]["vanilla"])) as pool:
        with (out / "duels.jsonl").open("x", buffering=1) as stream:
            for rows in pool.map(fight, (job + (args.pairs,) for job in product(labels, RIVALS, MODES, CAPS))):
                for row in rows:
                    print(json.dumps(row), file=stream)
        with (out / "pursuit.jsonl").open("x", buffering=1) as stream:
            for row in pool.map(chase, (who + job for who in chasers for job in chase_jobs), chunksize=6):
                print(json.dumps(row), file=stream)


if __name__ == "__main__":
    main()
