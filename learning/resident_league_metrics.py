"""Export working learning curves and fresh duel/pursuit metrics."""

import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
from statistics import mean, median


def records(path):
    with path.open() as stream:
        yield from map(json.loads, stream)


def aggregate(rows):
    stats = Counter()
    for r in rows:
        stats.update(r["stats"])
    n = len(rows)
    wins, timeouts = (sum(r[k] for r in rows) for k in ("win","timeouts"))
    taps, hits = stats["taps"],stats["accepted"]
    div = lambda x, y: x/y if y else None
    return dict(n=n,wins=wins,losses=n-wins-timeouts,timeouts=timeouts,score=(wins+.5*timeouts)/n,
                damage_margin=(stats["damage_dealt"]-stats["damage_taken"])/n,
                cps=div(20*taps,sum(r["ticks"] for r in rows)),
                hit_per_click=div(hits,taps), hp_per_click=div(stats["damage_dealt"],taps),
                far_click_fraction=div(stats["taps_far"],taps), crit_fraction=div(stats["criticals"],hits),
                rejection_fraction=div(stats["rejected"],stats["admitted"]),
                fleeing_jump_fraction=div(stats["pursuit_jump"],stats["pursuit_ground"]),
                first_contact_mean=div(stats["first_contact"],sum("first_contact" in r["stats"] for r in rows)),
                flee_tick_closure=div(stats["closing_flee"],stats["flee_ticks"]),
                sprint_takeoffs_per_duel=stats["sprint_takeoffs"]/n,
                sprint_after_attack_per_duel=stats["sprint_after_attack"]/n,
                overrides_per_duel=stats["stronger_overrides"]/n,
                blocked_incoming_per_duel=stats["blocked_incoming"]/n)


def chase(rows):
    n = len(rows)
    reached = [r["reach_tick"] for r in rows if r["reach_tick"] is not None]
    return dict(n=n,reach=len(reached)/n,damage=sum(r["damage_tick"] is not None for r in rows)/n,
                reach_tick_median=median(reached) if reached else None,
                server_geometric_reach=sum(r["server_reach_tick"] is not None for r in rows)/n,
                aim=sum(r["aim_decisions"] is not None for r in rows)/n,
                sprint_takeoffs=mean(r["sprint_takeoffs"] for r in rows),
                far_click_fraction=sum(r["out_taps"] for r in rows)/max(1,sum(r["taps"] for r in rows)))


def dump(path, groups, summarize):
    with path.open("w") as out:
        writer = None
        for keys, rows in sorted(groups.items(),key=lambda item:str(item[0])):
            record = dict(keys,**summarize(rows))
            if writer is None:
                writer = csv.DictWriter(out,record)
                writer.writeheader()
            writer.writerow(record)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path)
    parser.add_argument("panel",type=Path)
    args = parser.parse_args()
    config = json.loads((args.run/"config.json").read_text())
    batch = config["width"]*config["length"]
    working, duels, pursuit = (defaultdict(list) for _ in range(3))
    for r in records(args.run/"evaluation.jsonl"):
        for cap,mode,rival in product_group(r["cap"], "sampled" if r["sampled"] else "greedy", r["rival"]):
            key = (("lineage",r["lineage"]),("iteration",r["iteration"]),("decisions",r["iteration"]*batch),
                   ("cap",cap),("mode",mode),("rival",rival))
            working[key].extend(r["rows"])
    for r in records(args.panel/"duels.jsonl"):
        for cap,mode,rival in product_group(r["cap"],r["mode"],r["rival"]):
            if rival=="nonpeer":
                continue
            duels[(("model",r["label"]),("cap",cap),("mode",mode),("rival",rival))].append(r)
    for r in records(args.panel/"pursuit.jsonl"):
        for style in (r["style"],"all"):
            pursuit[(("model",r["label"]),("cap",r["cap"]),("mode",r["mode"]),("style",style))].append(r)
    dump(args.panel/"working.csv",working,aggregate)
    dump(args.panel/"fresh.csv",duels,aggregate)
    dump(args.panel/"pursuit.csv",pursuit,chase)


def product_group(cap,mode,rival):
    from itertools import product

    return product((cap,"all"),(mode,"both"),(rival,"all") if rival=="peer" else (rival,"all","nonpeer"))


if __name__ == "__main__":
    main()
