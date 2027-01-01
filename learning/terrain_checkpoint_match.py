"""Fresh mirrored sampled cross-play between terrain checkpoints and flat references."""

import argparse
from collections import Counter, defaultdict
import csv
from concurrent.futures import ProcessPoolExecutor
from itertools import product
import json
from multiprocessing import get_context
from pathlib import Path

from learning.combat_stage0_review import initialize
from learning.terrain_edge_comparison import cps_fight
from learning.sustained_resume import digest

COURSES = ("flat", "platform", "wide-bridge", "wide-ledge")
CAPS = (6, 12, 30)
REFERENCES = ("A-q2", "B-final")
CANDIDATES = ("A-terrain", "B-terrain", "A-edge245", "B-edge245",
              "A-low245", "B-low245", "A-cont611", "B-cont611")
SEED = 216_705_000


def summarize(directory):
    plan = json.loads((directory / "plan.json").read_text())
    groups = defaultdict(Counter)
    seen = set()
    with (directory / "duels.jsonl").open() as stream:
        for line in stream:
            row = json.loads(line)
            key = tuple(row[k] for k in ("label", "rival", "course", "cap"))
            identity = (*key, row["seed"], row["side"])
            if identity in seen or row["opponent_cap"] != row["cap"]:
                raise ValueError(f"duplicate matchup or inconsistent CPS {identity}")
            seen.add(identity)
            groups[key][row["outcome"]] += 1
    keys = sorted(product(plan["candidates"], plan["references"], plan["courses"], plan["caps"]))
    expected = {(*key, plan["seed"] + i, seat)
                for key, i, seat in product(keys, range(plan["pairs"]), (0, 1))}
    if seen != expected:
        raise ValueError("incomplete checkpoint comparison")
    with (directory / "scores.csv").open("x") as stream:
        writer = csv.writer(stream)
        writer.writerow(("label", "rival", "course", "cps", "wins", "losses", "timeouts", "draws", "score"))
        for key in keys:
            win, loss, timeout, draw = (groups[key][outcome] for outcome in ("win", "loss", "timeout", "draw"))
            writer.writerow((*key, win, loss, timeout, draw, (win + .5 * (timeout + draw)) / (2 * plan["pairs"])))


def main():
    from diagnostics.compmc_duel import MODELS
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--pairs", type=int, default=8)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--summarize", action="store_true", help="score an existing panel without replaying bouts")
    args = parser.parse_args()
    if args.summarize:
        summarize(args.output)
        return
    if min(args.pairs, args.workers) < 1:
        parser.error("pairs and workers must be positive")
    root = Path.cwd()
    cfg = json.loads((root / "out/terrain-cps-continuation-30m/config.json").read_text())
    models = {name: str((root / MODELS[name][1]).resolve()) for name in (*CANDIDATES, *REFERENCES)}
    checksums = {name: digest(Path(path)) for name, path in models.items()}
    directory = args.output.resolve()
    directory.mkdir()
    (directory / "plan.json").write_text(json.dumps(dict(seed=SEED, pairs=args.pairs, caps=CAPS,
        courses=COURSES, mode="sampled", models=models, sha256=checksums,
        candidates=CANDIDATES, references=REFERENCES), indent=2) + "\n")
    tasks = ((label, rival, course, (cap, cap), i, min(4, args.pairs-i), SEED)
             for label, rival, course, cap, i in product(
                 CANDIDATES, REFERENCES, COURSES, CAPS, range(0, args.pairs, 4)))
    with ProcessPoolExecutor(args.workers, mp_context=get_context("spawn"), initializer=initialize,
                             initargs=(models, cfg["artifact_root"], cfg["combat_profiles"]["vanilla"])) as pool:
        with (directory / "duels.jsonl").open("x", buffering=1) as stream:
            for rows in pool.map(cps_fight, tasks):
                for row in rows:
                    print(json.dumps(row), file=stream)
    summarize(directory)


if __name__ == "__main__":
    main()
