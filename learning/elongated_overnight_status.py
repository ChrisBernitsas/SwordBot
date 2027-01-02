"""Inspect or stop the elongated terrain run using its local logs."""

import argparse
from collections import deque
import json
import os
from pathlib import Path
from statistics import median

from learning.terrain_cps_continuation import rows
from learning.terrain_overnight_status import outcomes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=("monitor","summary","stop","resumable"))
    parser.add_argument("run",type=Path)
    args = parser.parse_args()
    run = args.run
    if not (run/"config.json").is_file():
        parser.exit(1,f"No run configuration at {run}. Check {run}.launch.log.\n")
    config = json.loads((run/"config.json").read_text())
    if not config.get("elongated_overnight"):
        parser.exit(1,f"{run} is not an elongated terrain run.\n")
    recent = deque(maxlen=50)
    gates, latest, updates = [], {}, {}
    finished = None
    for row in rows(run/"progress.jsonl"):
        kind = row["kind"]
        if kind == "round":
            recent.append(row)
        elif kind == "update":
            updates[row["lineage"]] = row
        elif kind == "independent-gate":
            latest[row["lineage"]] = row
            gates.append(row)
        elif kind == "finished":
            finished = row
    try:
        pid = int((run/"pid").read_text())
        os.kill(pid,0)
    except (FileNotFoundError,ProcessLookupError):
        pid = None
    if args.command == "resumable":
        if not finished and pid is not None:
            parser.exit(1,f"Trainer PID {pid} is still present. Stop it gracefully before resuming.\n")
        return
    if args.command == "stop":
        if finished or pid is None:
            print("Trainer has finished." if finished else "No trainer process found. Check the launch log.")
        else:
            (run/"STOP").touch()
            print(f"Requested graceful stop for PID {pid}.")
        return
    if recent:
        elapsed = (finished or recent[-1])["seconds"]
        rate = median(r["decisions_per_second"] for r in recent)
        print(f"Update {recent[-1]['iteration']:,} | {elapsed/3600:.2f}/{config['seconds']/3600:g} h | {rate:,.0f} recent decisions/s")
    for label in "AB":
        if label in updates:
            row = updates[label]
            print(f"{label} | {row['cumulative_decisions']:,} run decisions | {row['ticks']:,} cumulative server ticks")
    selected = gates if args.command == "summary" else [latest[k] for k in "AB" if k in latest]
    for row in selected:
        m = row["metrics"]
        stats = m["metrics"]
        repeat = stats["repeated"]
        p = stats["pursuit"]
        cap = stats["flat_by_cap"]["30"]
        counts = dict(win=cap["wins"],loss=cap["losses"],draw=cap["draws"],timeout=cap["timeouts"])
        print(f"{row['lineage']} update {row['iteration']:,} | stage {row['stage']} | {row['decision']} | "
              f"flat 30 CPS {outcomes(counts)} | recovery {repeat['recovered']}/{repeat['n']} | "
              f"pursuit {p['reach']}/{p['n']} | damage/tap {stats['flat']['damage_per_click']:.3f}")
        edge = stats["edge"]
        long = stats["elongated"]
        print(f"  Flat low-CPS {m['retention']['low_delta']*100:+.1f} pp | "
              f"elongated score {long['score']:.1%}, voids without recent melee "
              f"{long['own_void_no_recent_melee']}/{long['bouts']} | "
              f"repeat melee survival {edge['survived_repeat']}/{edge['repeat_pressure']}")
        failures = [name for name,passed in m["criteria"].items() if not passed]
        if failures:
            print("  Below threshold " + ", ".join(failures))
    for gate in sorted((run/"gates").glob("round-*"))[-1:]:
        if not (gate/"metrics.json").is_file() and not finished:
            count = sum(sum(1 for _ in rows(path)) for path in gate.glob("*.jsonl"))
            print(f"Working gate {gate.name} under evaluation | {count:,} results logged")
    paths = sorted((run/"archive").glob("round-*.pt"),key=lambda p:int(p.stem.rsplit("-",1)[1]))
    if paths:
        print(f"Latest bundle {paths[-1]}")
    if args.command == "summary" and (run/"best-development.json").is_file():
        for key, row in json.loads((run/"best-development.json").read_text()).items():
            print(f"Working best {key}, update {row['iteration']:,} | {row['actor']}")
    if finished:
        print(f"Finished ({finished['reason']}).")
    elif pid is None:
        print("No trainer process and no clean completion marker. Check the launch log.")
    else:
        print(f"PID {pid} | {'graceful stop requested' if (run/'STOP').exists() else 'running'}")


if __name__ == "__main__":
    main()
