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
                combo_starts_per_100_hits=ratio(100*stats["own_combos"],stats["accepted"]),
                combo_interruptions_per_100_incoming=ratio(100*stats["incoming_combo_interruptions"],stats["incoming_hits"]),
                closing_flee=ratio(stats["closing_flee"], stats["flee_ticks"]),
                pursuit_jump=ratio(stats["pursuit_jump"], stats["pursuit_ground"]),
                chase_forward=ratio(stats["pursuing"],stats["flee_ticks"]),
                actual_sprint_takeoff_per_1000_decisions=ratio(1000*stats["fleeing_sprint_takeoff"],stats["decisions"]),
                damage_per_click=ratio(stats["damage_dealt"], stats["taps"]),
                accepted_per_click=ratio(stats["accepted"], stats["taps"]),
                mean_damage_margin=ratio(stats["damage_dealt"]-stats["damage_taken"],n),
                actual_cps=ratio(20*stats["taps"],sum(row["ticks"] for row in rows)),
                overrides=stats["stronger_overrides"], override_damage=stats["override_damage"],
                override_share=ratio(stats["stronger_overrides"],stats["accepted"]),
                attack_rejection_share=ratio(stats["rejected"],stats["admitted"]),
                reentries=stats["reentries"],reentry_ticks=ratio(stats["reentry_ticks"],stats["reentries"]),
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
        result = {(row["seed"],row["rival"],row["side"],row.get("course"),row.get("cap"),
                   row.get("opponent_cap")):outcome(row) for row in rows}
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
    courses, own_caps, opponent_caps = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
    rounds, cumulative = [], {}
    for row in log:
        if row["kind"] == "update":
            side = row["lineage"]
            courses[side].update(row["completed_courses"])
            own_caps[side].update(row.get("completed_own_cps", {}))
            opponent_caps[side].update(row.get("completed_opponent_cps", {}))
            cumulative[side] = row["cumulative_decisions"]
        elif row["kind"] == "round":
            rounds.append(row["decisions_per_second"])
    if set(cumulative) != set("AB") or any(n != terminal["decisions_per_lineage"] for n in cumulative.values()):
        raise ValueError(f"{run} has inconsistent learner counters")
    meta = dict(terminal, active_median_decisions_per_s=median(rounds),
                wall_decisions_per_s=sum(cumulative.values())/terminal["seconds"], courses=courses)
    if own_caps["A"]:
        meta.update(own_caps=own_caps, opponent_caps=opponent_caps)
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


CONTINUATION_REFERENCES = {
    "A-next-end": ("A-start", "A-bridge-reference"),
    "B-next-end": ("B-start", "B-legacy-end"),
}


def cps_references(label, overrides):
    return overrides.get(label, (f"{label[0]}-start", f"{label[0]}-legacy-end"))


def summarize_cps(review, report=None, *, continuation=False):
    report = review if report is None else report
    overrides = CONTINUATION_REFERENCES if continuation else {}
    groups = defaultdict(list)
    panels = defaultdict(list)
    for row in jsonl(review/"cps.jsonl"):
        label, course, cap, other_cap = (row[k] for k in ("label","course","cap","opponent_cap"))
        cell = (label,course,cap,other_cap)
        kit = "/".join(row["armor"])
        rtt_difference = row["rtt"][0] - row["rtt"][1]
        latency = "lower RTT" if rtt_difference < -20 else "higher RTT" if rtt_difference > 20 else "within 20 ms"
        for rival, equipment in (("all","all"),(row["rival"],"all"),("all",kit)):
            groups[(*cell,rival,equipment,"all")].append(row)
        groups[(*cell,"all","all",latency)].append(row)
        name = ("asym-low" if cap < other_cap else "asym-high") if cap != other_cap else (
            "sym-low" if cap <= 10 else "sym-mid" if cap < 30 else "sym-30")
        panels[label,course,name].append(row)
    columns = ("label","course","cap","opponent_cap","rival","equipment","latency")
    rows = [dict(zip(columns,key,strict=True),**duel_metrics(group)) for key,group in groups.items()]
    plan = json.loads((review/"plan.json").read_text())
    fixed = {k[:4]:v for k,v in groups.items() if k[4:] == ("all","all","all")}
    contrasts = []
    for (label,course,cap,other_cap), candidate in fixed.items():
        if len(candidate) != 8*plan["pairs"]:
            raise ValueError(f"incomplete CPS cell {label}/{course}/{cap}/{other_cap}")
        if label.endswith("-start"):
            continue
        for reference in cps_references(label, overrides):
            key = (reference,course,cap,other_cap)
            if reference != label and key in fixed:
                contrasts.append(dict(label=label,reference=reference,course=course,cap=cap,
                                      opponent_cap=other_cap,**paired_score(candidate, fixed[key])))
    pooled = []
    for (label,course,panel), candidate in panels.items():
        if not label.endswith("-end"):
            continue
        for reference in cps_references(label, overrides):
            if reference == label:
                continue
            key = (reference, course, panel)
            if key not in panels:
                raise ValueError(f"missing CPS reference {reference}/{course}/{panel} for {label}")
            pooled.append(dict(label=label,reference=reference,course=course,panel=panel,
                               **paired_score(candidate,panels[key])))
    if report != review:
        report.mkdir()
    table(report/"cps-cells.csv", rows)
    table(report/"cps-panels.csv", [dict(label=k[0],course=k[1],panel=k[2],**duel_metrics(group))
                                    for k,group in panels.items()])
    if contrasts:
        table(report/"cps-paired.csv", contrasts)
    if pooled:
        table(report/"cps-panel-paired.csv", pooled)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("review", type=Path)
    p.add_argument("--root", type=Path, default=Path("out"))
    p.add_argument("--cps-only", action="store_true", help="summarize the symmetric/asymmetric CPS panel")
    p.add_argument("--cps-runs", nargs=2, type=Path, metavar=("LEGACY", "WIDE"),
                   help="include the counters and working curves of both CPS training runs")
    p.add_argument("--cps-continuation", action="store_true", help="use the continuation-specific comparison references")
    p.add_argument("--report-dir", type=Path, help="write new CPS summary tables without changing the captured data")
    args = p.parse_args()
    if (args.cps_continuation or args.report_dir) and not args.cps_only:
        p.error("CPS report options require --cps-only")
    if args.cps_only:
        summarize_cps(args.review, args.report_dir, continuation=args.cps_continuation)
        if args.cps_runs:
            all_runs, curve = {}, []
            for arm, path in zip(("legacy","wide"),args.cps_runs,strict=True):
                all_runs[arm], rows = training(path)
                curve.extend(dict(arm=arm,**row) for row in rows)
            report = args.report_dir or args.review
            (report/"training-summary.json").write_text(json.dumps(all_runs,indent=2)+"\n")
            table(report/"working-curves.csv",curve)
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
