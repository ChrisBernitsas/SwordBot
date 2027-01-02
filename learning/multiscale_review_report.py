"""Summarize completed multiscale duel, intervention and working-gate banks."""

import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
from random import Random
from statistics import mean

from learning.multiscale_review import SEEDS
from learning.terrain_pilot_report import duel_metrics


SCORE = {"win": 1., "loss": 0., "draw": .5, "timeout": .5}


def records(path):
    with path.open() as stream:
        return [json.loads(line) for line in stream]


def complete(directory):
    plan = json.loads((directory / "plan.json").read_text())
    rows = records(directory / "duels.jsonl")
    keys = {(r["label"], r["rival"], r["course"], r["cap"], r["seed"], r["side"]) for r in rows}
    expected = {(label, rival, course, cap, seed, side)
                for label in plan["labels"] for rival in plan["rivals"] for course in plan["courses"]
                for cap in plan["caps"] for seed in range(plan["seed"] + plan["index_start"],
                   plan["seed"] + plan["index_start"] + plan["pairs"]) for side in (0, 1)
                if label != rival and (plan["phase"] != "ablate" or rival in ("P4", "HumanReentryLive"))}
    if keys != expected or len(rows) != len(keys) or any(r["opponent_cap"] != r["cap"] for r in rows):
        raise ValueError(f"incomplete or duplicate matchup in {directory}")
    if plan["seed"] not in SEEDS.values():
        raise ValueError(f"unexpected evaluation seed in {directory}")
    return rows


def aggregate(rows):
    groups = defaultdict(list)
    for row in rows:
        label, course, rival, cap = (row[k] for k in ("label", "course", "rival", "cap"))
        pool = "scripted" if rival in ("P4", "HumanReentryLive") else "learned"
        for opponent, limit in ((pool, 0), (pool, cap), (rival, 0), (rival, cap), ("all", 0)):
            groups[label, course, opponent, limit].append(row)
    for (label, course, opponent, cap), games in sorted(groups.items()):
        yield dict(label=label, course=course, opponent=opponent, cap=cap, **duel_metrics(games))


def ablation_contrasts(rows):
    groups = defaultdict(dict)
    for row in rows:
        key = tuple(row[k] for k in ("rival", "cap", "seed", "side"))
        groups[row["label"], row["course"]][key] = SCORE[row["outcome"]]
    for (label, course), patch in sorted(groups.items()):
        full, separator, variant = label.partition("-no-")
        if not separator:
            continue
        original = groups[full, course]
        if patch.keys() != original.keys():
            raise ValueError("unmatched ablation")
        changes = defaultdict(list)
        for key, score in patch.items():
            changes[key[2]].append(score - original[key])
        clusters = [mean(values) for values in changes.values()]
        rng = Random(7054)
        bootstrap = sorted(mean(rng.choices(clusters, k=len(clusters))) for _ in range(3000))
        yield dict(label=full, removed=variant, course=course, bouts=len(patch), seed_clusters=len(clusters),
                   score_delta=mean(clusters), bootstrap_low=bootstrap[75], bootstrap_high=bootstrap[2924])


def gate_curve(path):
    config = json.loads((path / "config.json").read_text())
    decisions_per_update = config["width"] * config["length"]
    for file in sorted((path / "gates").glob("round-*/metrics.json")):
        iteration = int(file.parent.name.rsplit("-", 1)[1])
        for lineage, entry in json.loads(file.read_text()).items():
            m = entry.get("metrics", entry)
            yield dict(iteration=iteration, lineage=lineage, decisions=iteration * decisions_per_update,
                       **{c: m[c]["score"] for c in ("flat", "platform", "elongated", "wide-bridge", "edge")},
                       single=m["single"]["recovered"], single_n=m["single"]["n"],
                       double=m["repeated"]["recovered"], double_n=m["repeated"]["n"],
                       melee=m["edge"]["survived_repeat"], melee_n=m["edge"]["repeat_pressure"],
                       outward_disp=m["edge"]["outward_displacement"],
                       flat_damage_per_click=m["flat"]["damage_per_click"], pursuit=m["pursuit"]["rate"],
                       quality=entry.get("quality"), continuation=entry.get("continue"),
                       proficiency=entry.get("advance"))


def table(output, rows):
    rows = list(rows)
    with output.open("x") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("run", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--screen", type=Path, required=True)
    p.add_argument("--confirm", type=Path, nargs="+", required=True)
    p.add_argument("--ablation", type=Path, required=True)
    args = p.parse_args()
    screen, ablation = complete(args.screen), complete(args.ablation)
    confirmed = [row for path in args.confirm for row in complete(path)]
    identities = {(r["label"], r["rival"], r["course"], r["cap"], r["seed"], r["side"]) for r in confirmed}
    if len(identities) != len(confirmed):
        raise ValueError("confirmation panels overlap")
    args.output.mkdir()
    for label, rows in (("screen", screen), ("confirm", confirmed), ("ablation", ablation)):
        table(args.output / f"{label}.csv", aggregate(rows))
    table(args.output / "ablation-contrasts.csv", ablation_contrasts(ablation))
    table(args.output / "working-curves.csv", gate_curve(args.run))


if __name__ == "__main__":
    main()
