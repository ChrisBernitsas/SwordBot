"""Summarize the fresh sustained V2 audit and export the full training curves."""

import argparse
from collections import Counter, defaultdict
import csv
from itertools import product
import json
from pathlib import Path
from statistics import mean

from learning.nextgen_report import armor_group, latency_group, paired_delta, summary

MODELS = ("A40", "A80", "A120", "A162", "B40", "B80", "B120", "B162")
REFERENCES = ("B-73907", "FrozenV3", "FrozenV4", "FrozenApproach")
MODES = ("sampled", "greedy")


def outcomes(rows):
    wins = sum(r["win"] for r in rows)
    times = sum(r["timeouts"] for r in rows)
    return dict(n=len(rows), w=wins, l=len(rows)-wins-times, t=times,
                score=(wins+.5*times)/len(rows) if rows else None)


def mirror(row):
    return dict(win=not row["win"] and not row["timeouts"], timeouts=row["timeouts"])


def load(path):
    with path.open() as stream:
        return [json.loads(line) for line in stream]


def summarize(folder):
    models = set((*MODELS, *REFERENCES))
    matrix, caps, external, rivals = (defaultdict(list) for _ in range(4))
    for row in load(folder / "fights.jsonl"):
        a, b, mode = (row[k] for k in ("label", "rival", "mode"))
        if row["bank"] == "cps":
            caps[a, mode, row["cap"]].append(row)
        elif b in models:
            matrix[mode, a, b].append(row)
            matrix[mode, b, a].append(mirror(row))
        else:
            external[a, mode].append(row)
            rivals[a, mode, b].append(row)
    result = dict(matrix={}, checkpoints={}, rivals={}, caps={}, stratified={}, paired={}, forks={})
    for mode in MODES:
        result["matrix"][mode] = {a: {b: outcomes(matrix[mode, a, b])
                                      for b in (*MODELS, *REFERENCES) if b != a}
                                  for a in (*MODELS, *REFERENCES)}
    for label, mode in product((*MODELS, "B-73907"), MODES):
        key = f"{label} {mode}"
        rows = external[label, mode]
        if not rows:
            continue
        archive = [r for rival in REFERENCES if rival != label for r in matrix[mode, label, rival]]
        claude = [r for r in rows if r["rival"].startswith("bot:")]
        scripts = [r for r in rows if not r["rival"].startswith("bot:")]
        result["checkpoints"][key] = dict(external=outcomes(rows), claude=outcomes(claude),
            scripts=outcomes(scripts), archive=outcomes(archive), behavior=summary(rows),
            retreat_behavior=summary([r for r in rows if r["rival"] in ("HumanReentryLive", "HeldoutRetreat",
                                                                        "TunedSpacer", "bot:spacer-strong")]))
        result["rivals"][key] = {b: outcomes(group) for (a, m, b), group in rivals.items()
                                 if (a, m) == (label, mode)}
        result["stratified"][key] = {}
        for field, classifier in (("distance", lambda r: r["band"]), ("armor", armor_group),
                                  ("rtt", latency_group)):
            groups = defaultdict(list)
            for row in rows:
                groups[classifier(row)].append(row)
            result["stratified"][key][field] = {group: outcomes(games) for group, games in groups.items()}
        if label in MODELS and not label.endswith("40"):
            result["paired"][key] = paired_delta(rows, external[f"{label[0]}40", mode])
    result["caps"] = {f"{actor} {mode} {cap}": dict(outcomes(rows), behavior=summary(rows))
                      for (actor, mode, cap), rows in caps.items()}
    if (folder / "recorded-reentry.jsonl").is_file():
        groups = defaultdict(list)
        for row in load(folder / "recorded-reentry.jsonl"):
            key = "old simulated control" if row["model"] in ("live-A", "B40") else f"{row['model']} {row['mode']}"
            groups[key].append(row)
        for key, rows in groups.items():
            first = Counter(r["first"] for r in rows)
            result["forks"][key] = dict(n=len(rows), human_first=first[0], bot_first=first[1], no_hits=first[None],
                human_first_critical=sum(r["first"] == 0 and r["first_crit"] for r in rows),
                human_damage_margin=mean(r["damage"][0]-r["damage"][1] for r in rows),
                observed_margin=mean(r["observed_margin"] for r in rows),
                observed_human_first=sum(r["observed_first"] == "human" for r in rows),
                observed_bot_first=sum(r["observed_first"] == "bot" for r in rows))
    return result


def display(result):
    order = (*MODELS, "B-73907")
    lines = ["# Fresh checkpoint scorecards", "", "Cells show wins/losses/timeouts and half-credit score.", "",
             "| Policy and mode | External | Claude | Repo scripts | Archived |",
             "|---|---:|---:|---:|---:|"]

    def cell(record):
        if record["score"] is None:
            return "—"
        return f"{record['w']}/{record['l']}/{record['t']} ({record['score']:.1%})"

    for label, mode in product(order, MODES):
        key = f"{label} {mode}"
        scores = result["checkpoints"][key]
        lines.append("| " + " | ".join([key, *(cell(scores[k]) for k in
                     ("external", "claude", "scripts", "archive"))]) + " |")
    for mode, subset in result["matrix"].items():
        rivals = (*MODELS, *REFERENCES)
        lines.extend(("", f"## {mode.capitalize()} reciprocal cross-play", "",
                      "Cells show W/L/T from the row policy's perspective. Every other cell has 24 fights.", "",
                      "| Policy | " + " | ".join(rivals) + " |",
                      "|---|" + ("---:|" * len(rivals))))
        for label in rivals:
            cells = [subset[label].get(rival) for rival in rivals]
            values = ["—" if data is None else f"{data['w']}/{data['l']}/{data['t']}" for data in cells]
            lines.append("| " + " | ".join([label, *values]) + " |")
    return "\n".join(lines) + "\n"


def write_curves(run, output):
    def add(row, writer):
        result = row["result"]
        n = result["n"]
        w, t = round(n*result["win"]), round(n*result["timeouts"])
        writer.writerow((row["lineage"], row["ticks"], row["wall_seconds"], row["bank"], row["mode"],
                         row["complete"], w, n-w-t, t, result["score"]))

    with (run / "evaluation.jsonl").open() as source, output.open("w") as target:
        writer = csv.writer(target)
        writer.writerow(("lineage", "ticks", "cumulative_seconds", "bank", "mode",
                         "complete", "wins", "losses", "timeouts", "score"))
        for line in source:
            add(json.loads(line), writer)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = summarize(args.output)
    (args.output / "summary.json").write_text(json.dumps(result, indent=2) + "\n")
    (args.output / "scorecards.md").write_text(display(result))
    write_curves(args.run, args.output / "training-curves.csv")


if __name__ == "__main__":
    main()
