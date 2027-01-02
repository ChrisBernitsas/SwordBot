"""Summarize the matched terrain pilot, with censored melee recoveries."""

import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
from random import Random
from statistics import mean, median

from learning.multiscale_review_report import SCORE, records, table
from learning.terrain_pilot_report import duel_metrics
from learning.terrain_overnight import recovery_check


def recovery(rows):
    traces = [r["edge_trace"] for r in rows]
    events = [i for t in traces for i in t["impulses"] if 0 < i["margin_before_step"] <= 1.5]
    complete, stable, censored, void_before_return = 0, 0, 0, 0
    exposed_ticks = sum(t["pre_hit_ticks"] for t in traces)
    for row in rows:
        for impulse in row["edge_trace"]["impulses"]:
            if not 0 < impulse["margin_before_step"] <= 1.5:
                continue
            if "stable_return_tick" in impulse:
                stable += 1
            elif row["stats"].get("own_void") and row["ticks"] - impulse["tick"] <= 35:
                void_before_return += 1
            elif impulse["observed_ticks"] == 35:
                complete += 1
            else:
                censored += 1
    return dict(pre_hit_ticks=exposed_ticks,
                pre_hit_edge_ticks=sum(t["pre_hit_edge_ticks"] for t in traces),
                pre_hit_inward=mean(t["pre_hit_inward"] for t in traces),
                close_impulses=len(events), stable_returns=stable,
                void_before_return=void_before_return, observed_no_return=complete, censored=censored)


def duel_tables(rows, target):
    groups = defaultdict(list)
    for row in rows:
        key = row["label"], row["course"], row["rival"]
        groups[(*key, row["cap"])].append(row)
        groups[(*key, 0)].append(row)
    for subset, prefix in (("duels", groups), ("recovery", {k: r for k, r in groups.items() if k[1] == "edge"})):
        table(target/f"{subset}.csv",
              (dict(zip(("label","course","rival","cap"), key, strict=True), **duel_metrics(rows),
                    **(recovery(rows) if subset == "recovery" else {}))
               for key, rows in sorted(prefix.items())))

    matches = defaultdict(dict)
    for row in rows:
        key = row["rival"], row["seed"], row["cap"], row["side"]
        matches[row["label"],row["course"]][key] = SCORE[row["outcome"]]
    changes = []
    for lineage in "AB":
        for course in sorted({r["course"] for r in rows}):
            first, second = (matches[f"{lineage}-{arm}", course] for arm in ("control","contested"))
            if first.keys() != second.keys():
                raise ValueError(f"unmatched duel identity in {lineage}/{course}")
            by_seed = defaultdict(list)
            for k, value in first.items():
                by_seed[k[1]].append(second[k]-value)
            clustered = [mean(values) for values in by_seed.values()]
            rng = Random(72408)
            draws = sorted(mean(rng.choices(clustered,k=len(clustered))) for _ in range(3000))
            changes.append(dict(lineage=lineage,course=course,bouts=len(first),seed_clusters=len(clustered),
                                delta=mean(clustered),low=draws[75],high=draws[2924]))
    table(target/"matched-contrasts.csv",changes)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("pilot",type=Path)
    p.add_argument("bank",type=Path)
    p.add_argument("output",type=Path)
    a=p.parse_args()
    rows=records(a.bank/"duels.jsonl")
    pursuits=records(a.bank/"pursuit.jsonl")
    plan=json.loads((a.bank/"plan.json").read_text())
    probes=records(a.bank/"diagnostic.jsonl")
    if len(rows)!=plan["duel_count"] or len(pursuits)!=plan["pursuit_count"] or len(probes)!=plan["probe_count"]:
        raise ValueError("incomplete matched panel")
    ids={(r["label"],r["rival"],r["course"],r["cap"],r["seed"],r["side"]) for r in rows}
    if len(ids)!=len(rows):
        raise ValueError("duplicate matchup")
    a.output.mkdir()
    duel_tables(rows,a.output)
    table(a.output/"diagnostic.csv",
          (dict(label=label, repeated=repeated, **recovery_check(probes,label,repeated))
           for label in ("Redirect","Guard") for repeated in (False,True)))
    with (a.output/"pursuit.csv").open("x") as stream:
        writer=csv.writer(stream)
        writer.writerow(("label","style","n","reach","server_reach","hit","median_reach_ticks","mean_sprint_takeoff"))
        for label in dict.fromkeys(r["label"] for r in pursuits):
            for style in ("all",*sorted({r["style"] for r in pursuits})):
                cells=[r for r in pursuits if r["label"]==label and (style=="all" or r["style"]==style)]
                successes=[r["reach_tick"] for r in cells if r["reach_tick"] is not None]
                writer.writerow((label,style,len(cells),len(successes),
                                 sum(r["server_reach_tick"] is not None for r in cells),
                                 sum(r["damage_tick"] is not None for r in cells),
                                 median(successes) if successes else None,mean(r["sprint_takeoffs"] for r in cells)))
    stats={}
    for arm in ("control","contested"):
        log=records(a.pilot/arm/"progress.jsonl")
        done=log[-1]
        if not done["matched"] or done["decisions_by_lineage"]!={k:12042240 for k in "AB"}:
            raise ValueError(f"incomplete {arm} training")
        rounds=[r for r in log if r["kind"]=="round"]
        assignments={k:Counter() for k in "AB"}
        for row in log:
            if row["kind"]=="update":
                assignments[row["lineage"]].update(row["completed_courses"])
        stats[arm]=dict(done, courses=assignments,
                        wall_decisions_s=sum(done["decisions_by_lineage"].values())/done["seconds"],
                        **{k:median(r[k] for r in rounds)
                           for k in ("decisions_per_second","ticks_per_second","collection_s","ppo_wall_s")})
    (a.output/"training.json").write_text(json.dumps(stats,indent=2)+"\n")


if __name__=="__main__":
    main()
