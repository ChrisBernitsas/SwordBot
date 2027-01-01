"""Monitor and assess the bounded, independently staged CPS continuation."""

import argparse
from collections import Counter, defaultdict, deque
import json
import os
from pathlib import Path
from statistics import median

from learning.terrain_overnight_status import outcomes


def rows(path):
    if path.is_file():
        with path.open() as stream:
            for line in stream:
                if not line.endswith("\n"):
                    break
                yield json.loads(line)


def checkpoint(run, progress):
    if not progress or progress[-1]["kind"] != "finished":
        raise ValueError(f"trainer has no clean completion marker in {run}")
    cut = progress[-1]["iteration"]
    if not (run/"archive"/f"round-{cut:05d}.pt").is_file():
        raise ValueError(f"completed trainer is missing its checkpoint at update {cut}")
    return cut


def assess(run):
    from learning.terrain_overnight import course_check, recovery_check, retention_check
    from learning.terrain_pilot_report import duel_metrics

    directory = run/"development"
    cuts = defaultdict(list)
    for row in rows(directory/"cps.jsonl"):
        if row["cap"] == row["opponent_cap"] and row["cap"] in (6,12,30):
            cuts[row["label"],row["course"]].append(row)
    impulse = list(rows(directory/"edge.jsonl"))
    results = {}
    for side, reference in (("A","A-bridge-reference"),("B","B-legacy-end")):
        label, start = f"{side}-next-end", f"{side}-start"
        def course_rows(name, course):
            return [r for r in cuts[name,course] if r["cap"]==12]

        flat = retention_check(cuts[label,"flat"],cuts[start,"flat"])
        extra_flat = retention_check(cuts[label,"flat"],cuts[reference,"flat"])
        courses = {c:course_check(course_rows(label,c),course_rows(start,c),c)
                   for c in ("platform","wide-bridge","wide-ledge")}
        edge, bridge = (duel_metrics(course_rows(label,c)) for c in ("edge","wide-bridge"))
        baseline_bridge = duel_metrics(course_rows(reference,"wide-bridge"))
        gates = dict(flat=flat["passes"], reference_flat=extra_flat["passes"],
                     platform=courses["platform"]["passes"], bridge=courses["wide-bridge"]["passes"],
                     edge_score=edge["score"]>=.55, edge_void=edge["own_void"]/edge["bouts"]<=.25,
                     bridge_void=bridge["own_void"]/bridge["bouts"]<=.10,
                     bridge_retention=bridge["score"]>=baseline_bridge["score"]-1/12-1e-9,
                     repeat_melee=edge["repeat_pressure"]>=60
                     and edge["survived_repeat"]/edge["repeat_pressure"]>=.65,
                     coverage=min(edge["bouts"],bridge["bouts"])>=192)
        for cap in (6,30):
            sample = [r for r in cuts[label,"wide-bridge"] if r["cap"]==cap]
            base = [r for r in cuts[reference,"wide-bridge"] if r["cap"]==cap]
            current, old = duel_metrics(sample), duel_metrics(base)
            gates[f"bridge_{cap}_retention"] = (current["score"]>=old["score"]-1/12-1e-9
                                                 and current["own_void"]/current["bouts"]<=.10)
        if side == "B":
            gates["wide_ledge"] = courses["wide-ledge"]["passes"]
        results[side] = dict(passes=all(gates.values()),criteria=gates, initializer=flat,
                             reference=extra_flat, reference_label=reference, courses=courses,
                             edge=edge, bridge=bridge, single_probe=recovery_check(impulse,label,False),
                             repeat_probe=recovery_check(impulse,label,True))
    with (directory/"retention.json").open("x") as stream:
        json.dump(results,stream,indent=2)
        stream.write("\n")


def status(run, progress, full):
    if not (run/"config.json").is_file():
        raise ValueError(f"trainer has not initialized at {run}. Check {run}.launch.log")
    cfg = json.loads((run/"config.json").read_text())
    rounds = [r for r in progress if r["kind"]=="round"]
    finished = progress[-1] if progress and progress[-1]["kind"]=="finished" else None
    latest = {}
    for row in progress:
        if row["kind"]=="update":
            latest[row["lineage"]] = row
    for side, stage in zip("AB",(cfg["terrain_stage"],cfg["terrain_stage_b"]),strict=True):
        count = latest.get(side,{}).get("cumulative_decisions",0)
        print(f"{side} Stage {stage} | {count:,}/{cfg['decisions_per_lineage']:,} additional decisions")
    if rounds:
        elapsed = (finished or rounds[-1])["seconds"]
        rate = median(r["decisions_per_second"] for r in deque(rounds,maxlen=50))
        print(f"Update {rounds[-1]['iteration']} | {elapsed/60:.1f} min | {rate:,.0f} combined decisions/s, recent active median")
    checkpoints = sorted((run/"archive").glob("round-*.pt"))
    if checkpoints:
        print(f"Latest checkpoint {checkpoints[-1]}")
    if finished:
        print(f"Trainer finished ({finished['reason']})")
    elif (run/"STOP").exists():
        print("Graceful stop requested")
    else:
        try:
            pid = int((run/"pid").read_text())
            os.kill(pid,0)
        except (ProcessLookupError,FileNotFoundError):
            print("Trainer process missing. Check the launch log.")
        else:
            print(f"Trainer running (PID {pid})")
    working = defaultdict(Counter)
    for row in rows(run/"evaluation-summary.jsonl"):
        if row["sampled"] and row["rival"] != "peer":
            iteration = row["iteration"]
            counts = dict(win=row["wins"],loss=row["losses"],draw=row["draws"],timeout=row["timeouts"])
            working[iteration,row["lineage"]].update(counts)
    expected = (cfg["evaluation_cells_per_profile"]//12-1)*cfg["eval_pairs"]*2*3
    complete = [i for i in sorted({i for i,_ in working})
                if all(sum(working[i,k].values())==expected for k in "AB")]
    for iteration in (complete if full else complete[-1:]):
        print(f"Working evaluation {iteration} | A {outcomes(working[iteration,'A'])} | B {outcomes(working[iteration,'B'])}")
    review = run/"development"
    if (review/"retention.json").is_file():
        for side, row in json.loads((review/"retention.json").read_text()).items():
            edge = row["edge"]
            failed = [name for name, passed in row["criteria"].items() if not passed]
            print(f"{side} final development | {'pass' if row['passes'] else 'hold'}"
                  f" | edge repeat survival {edge['survived_repeat']}/{edge['repeat_pressure']}"
                  f" | flat low-CPS delta {row['initializer']['low_delta']*100:+.1f} pp")
            if failed:
                print("  Below criteria " + ", ".join(failed))
        print(f"Final results {review}")
    elif review.is_dir():
        duels = sum(1 for _ in rows(review/"cps.jsonl"))
        print(f"Final development review | {duels:,} bouts recorded | see launch log for status")
    elif finished and not (run/"STOP").exists():
        print("Final development review pending. See launch log.")
    if full and rounds:
        collection = sum(r.get("collection_s",0) for r in rounds)
        ppo = sum(r.get("ppo_wall_s",0) for r in rounds)
        evaluations = sum(r["wall_s"] for r in progress if r["kind"]=="evaluation")
        print(f"Collection {collection:.1f} s | PPO {ppo:.1f} s | working evaluations {evaluations:.1f} s")
        if finished and finished["seconds"]:
            decisions = 2*finished["decisions_per_lineage"]
            print(f"Training wall throughput {decisions/finished['seconds']:,.0f} combined decisions/s")
        snapshots = [r for r in progress if r["kind"]=="profile"]
        if snapshots:
            timings = [c for r in snapshots for c in r["collection"]]
            systems = defaultdict(float)
            optimizer = Counter()
            for sample in snapshots:
                for part in sample["ppo"]:
                    optimizer.update(part)
            for collection in timings:
                for worker in collection["worker"]:
                    for key in ("native_s","v2_inference_s","historical_inference_s","dispatch_s","packing_s"):
                        systems[key] += worker.get(key,0)
            peak = max(rss for collection in timings for rss in collection["worker_peak_rss_mib"])
            print(f"{len(snapshots)} profile samples | highest individual worker RSS {peak:.1f} MiB")
            print("Sampled worker seconds " + ", ".join(f"{k.removesuffix('_s')} {v:.2f}" for k,v in systems.items()))
            print("Sampled learner seconds " + ", ".join(f"{k.removesuffix('_s')} {v:.2f}" for k,v in optimizer.items()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=("status","summary","checkpoint","assess"))
    parser.add_argument("run",type=Path)
    args = parser.parse_args()
    progress = list(rows(args.run/"progress.jsonl"))
    try:
        if args.mode == "checkpoint":
            print(checkpoint(args.run,progress))
        elif args.mode == "assess":
            assess(args.run)
        else:
            status(args.run,progress,args.mode=="summary")
    except ValueError as error:
        parser.exit(1,f"{error}\n")


if __name__ == "__main__":
    main()
