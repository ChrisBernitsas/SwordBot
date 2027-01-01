"""Summarize matched terrain-pilot training and the fixed development bank."""

import argparse
from collections import Counter, defaultdict
import csv
import json
from math import sqrt
from pathlib import Path
from statistics import mean, median, stdev

from learning.overnight_checkpoint_review import jsonl
from learning.terrain_overnight import recovery_check, retention_check

ARMS = ("control", "centered", "contested")


def ratio(num, denom):
    return num / denom if denom else None


def duel_metrics(rows):
    outcomes = Counter(row["outcome"] for row in rows)
    stats = Counter()
    for row in rows:
        stats.update(row["stats"])
    repeats = [row for row in rows if row["stats"].get("repeat_pressure")]
    n = len(rows)
    return dict(bouts=n, wins=outcomes["win"], losses=outcomes["loss"],
                timeouts=outcomes["timeout"], draws=outcomes["draw"],
                score=ratio(outcomes["win"]+.5*(outcomes["timeout"]+outcomes["draw"]), n),
                own_void=stats["own_void"], own_void_no_recent_melee=stats["own_void_no_recent_melee"],
                opponent_void=stats["opponent_void"], repeat_pressure=len(repeats),
                survived_repeat=sum(not row["stats"].get("own_void") for row in repeats),
                outward_displacement=ratio(stats["peak_out_per_impulse_sum"],stats["outward_impulses"]),
                own_combos=stats["own_combos"], combo_interruptions=stats["incoming_combo_interruptions"],
                closing_flee=ratio(stats["closing_flee"], stats["flee_ticks"]),
                pursuit_jump=ratio(stats["pursuit_jump"], stats["pursuit_ground"]),
                damage_per_click=ratio(stats["damage_dealt"], stats["taps"]),
                accepted_per_click=ratio(stats["accepted"], stats["taps"]),
                far_tap_share=ratio(stats["taps_far"], stats["taps"]),
                far_sneak=ratio(stats["far_sneak"], stats["far"]),
                far_block=ratio(stats["far_use"], stats["far"]),
                far_jump=ratio(stats["far_jump"], stats["far_ground"]),
                far_up=ratio(stats["far_up"], stats["far"]),
                fast_turns=ratio(stats["yaw_over_27"], stats["decisions"]),
                rapid_turn_reversals=ratio(stats["rapid_yaw_reversal"], stats["decisions"]))


def paired_score(candidate, baseline):
    def outcome(row):
        return {"win": 1., "loss": 0., "draw": .5, "timeout": .5}[row["outcome"]]

    def index(rows):
        result = {(row["seed"],row["rival"],row["side"]):outcome(row) for row in rows}
        if len(result) != len(rows):
            raise ValueError("duplicate scenario, rival and seat in paired panel")
        return result

    new, old = index(candidate), index(baseline)
    if not new or new.keys() != old.keys():
        raise ValueError("paired comparison requires identical scenario coverage")
    by_seed = defaultdict(list)
    for key in new:
        by_seed[key[0]].append(new[key]-old[key])
    deltas = [mean(chunk) for chunk in by_seed.values()]
    estimate = mean(deltas)
    # The fixed panel has 24 seed clusters. This is the rounded two-sided
    # 95% Student t critical value for its 23 degrees of freedom.
    radius = 2.07 * stdev(deltas)/sqrt(len(deltas)) if len(deltas) == 24 else None
    return dict(score_delta=estimate, paired_seeds=len(deltas),
                nominal_low=estimate-radius if radius is not None else None,
                nominal_high=estimate+radius if radius is not None else None)


def training(run):
    log = jsonl(run/"progress.jsonl")
    terminal = log[-1]
    cfg = json.loads((run/"config.json").read_text())
    if terminal["kind"] != "finished" or not terminal["matched"]:
        raise ValueError(f"{run} did not complete its matched decision budget")
    courses = defaultdict(Counter)
    rounds, cumulative = [], {}
    for row in log:
        if row["kind"] == "update":
            courses[row["lineage"]].update(row["completed_courses"])
            cumulative[row["lineage"]] = row["cumulative_decisions"]
        elif row["kind"] == "round":
            rounds.append(row["decisions_per_second"])
    if set(cumulative) != set("AB") or any(n != terminal["decisions_per_lineage"] for n in cumulative.values()):
        raise ValueError(f"{run} has inconsistent learner counters")
    meta = dict(terminal, active_median_decisions_per_s=median(rounds),
                wall_decisions_per_s=sum(cumulative.values())/terminal["seconds"], courses=courses)
    curve = []
    for row in jsonl(run/"evaluation-summary.jsonl"):
        curve.append(dict(row, learner_decisions=min(cfg["length"]*cfg["width"]*row["iteration"],
                                                     terminal["decisions_per_lineage"])))
    return meta, curve


def table(path, rows):
    with path.open("x") as f:
        writer = csv.DictWriter(f, fieldnames=tuple(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def summarize_cps(review):
    groups = defaultdict(list)
    for row in jsonl(review/"cps.jsonl"):
        cell = (row["label"],row["cap"],row["opponent_cap"])
        kit = "/".join(row["armor"])
        for rival, equipment in (("all","all"),(row["rival"],"all"),("all",kit)):
            groups[(*cell,rival,equipment)].append(row)
    columns = ("label","cap","opponent_cap","rival","equipment")
    rows = [dict(zip(columns,key,strict=True),**duel_metrics(group)) for key,group in groups.items()]
    table(review/"cps-cells.csv", rows)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("review", type=Path)
    p.add_argument("--root", type=Path, default=Path("out"))
    p.add_argument("--cps-only", action="store_true", help="summarize the symmetric/asymmetric CPS panel")
    args = p.parse_args()
    if args.cps_only:
        summarize_cps(args.review)
        return
    all_runs, curve = {}, []
    for arm in ARMS:
        data, rows = training(args.root/f"terrain-edge-{arm}-p1")
        all_runs[arm] = data
        curve += [dict(arm=arm, **row) for row in rows]
    (args.review/"training-summary.json").write_text(json.dumps(all_runs, indent=2)+"\n")
    table(args.review/"working-curves.csv", curve)

    plan = json.loads((args.review/"plan.json").read_text())
    labels = tuple(plan["cuts"])
    cells = defaultdict(list)
    for row in jsonl(args.review/"duels.jsonl"):
        label, course, cap = (row[k] for k in ("label","course","cap"))
        for rival in (row["rival"], "all"):
            cells[label,course,cap,rival].append(row)
    metrics = [dict(label=k[0],course=k[1],cap=k[2],rival=k[3],**duel_metrics(rows))
               for k, rows in cells.items()]
    expected_cells = (("flat",6),("flat",12),("flat",30),("platform",12),("edge",12),("wide-bridge",12))
    for label in labels:
        for course, cap in expected_cells:
            rows = cells[label,course,cap,"all"]
            if len(rows) != 2*4*plan["pairs"]:
                raise ValueError(f"incomplete fixed development cell {label}/{course}/{cap}")
    table(args.review/"development-cells.csv", metrics)
    contrasts = []
    for label in labels:
        if label.endswith("-start"):
            continue
        comparisons = [f"{label[0]}-start"]
        control = f"{label[0]}-control-{label.rsplit('-',1)[-1]}"
        if control != label and control in labels:
            comparisons.append(control)
        for other in comparisons:
            for course, cap in expected_cells:
                contrast = paired_score(cells[label,course,cap,"all"], cells[other,course,cap,"all"])
                contrasts.append(dict(label=label, reference=other,course=course,cap=cap,**contrast))
    table(args.review/"paired-contrasts.csv", contrasts)
    overall = {(r["label"],r["course"],r["cap"]):r for r in metrics if r["rival"] == "all"}
    probes = jsonl(args.review/"edge.jsonl")
    gates = {}
    for label, course, cap in overall:
        if course != "edge":
            continue
        original = f"{label[0]}-start"
        flat = [r for k, rows in cells.items() if k[0] == label and k[1] == "flat" and k[3] == "all" for r in rows]
        base = [r for k, rows in cells.items() if k[0] == original and k[1] == "flat" and k[3] == "all" for r in rows]
        retention = retention_check(flat, base)
        edge, bridge = (overall[label, key, cap] for key in ("edge", "wide-bridge"))
        passes = dict(retention=retention["passes"], edge_score=edge["score"] >= .55,
                      edge_void=edge["own_void"]/edge["bouts"] <= .25,
                      repeated_melee=edge["repeat_pressure"] >= 60
                      and edge["survived_repeat"]/edge["repeat_pressure"] >= .65,
                      bridge_void=bridge["own_void"]/bridge["bouts"] <= .10,
                      coverage=min(edge["bouts"],bridge["bouts"]) >= 192)
        gates[label] = dict(retention=retention, criteria=passes,
                            eligible_for_confirmation=all(passes.values()),
                            single=recovery_check(probes,label,False),
                            repeated=recovery_check(probes,label,True))
    (args.review/"progression.json").write_text(json.dumps(gates, indent=2)+"\n")


if __name__ == "__main__":
    main()
