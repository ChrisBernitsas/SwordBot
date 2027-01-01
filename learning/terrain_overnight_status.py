"""Summarize a staged terrain training run from its line-buffered local logs."""

import argparse
import json
import os
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path)
    run = parser.parse_args().run
    progress = run/"progress.jsonl"
    if not progress.exists():
        parser.exit(1, f"No progress log at {progress}. Check the launch log.\n")
    latest = {}
    rates = {}
    with progress.open() as stream:
        for line in stream:
            if not line.endswith("\n"):
                break
            row = json.loads(line)
            kind = row["kind"]
            latest[(kind,row.get("lineage"))] = row
            if kind == "round":
                rates[row["iteration"] % 50] = row["decisions_per_second"]
    round_ = latest.get(("round",None))
    finished = latest.get(("finished",None))
    if round_:
        elapsed = (finished or round_)["seconds"]
        rate = sum(rates.values())/len(rates)
        print(f"Stage {round_['stage']} | flat rehearsal {round_['rehearsal']}% | update {round_['iteration']:,}"
              f" | {elapsed/3600:.2f} h | {rate:,.0f} combined decisions/s (last {len(rates)} updates)")
        for label in "AB":
            updates = latest.get(("update",label))
            if updates:
                print(f"{label}  {updates['cumulative_decisions']:,} additional decisions |"
                      f" {updates['ticks']:,} cumulative server ticks")
    if gate := latest.get(("gate",None)):
        print(f"Last gate at update {gate['iteration']:,}, stage {gate['stage']}: {gate['decision']}"
              f" | next stage {gate['next_stage']}, rehearsal {gate['rehearsal']}%")
        for label, stats in gate["metrics"].items():
            print(f"{label}  low-CPS delta {stats['retention']['low_delta']*100:+.2f} pp"
                  f" | repeat recovery {stats['repeated']['recovered']}/{stats['repeated']['n']}"
                  f" | gate {'pass' if stats['passes'] else 'fail'}")
            for cap, counts in stats["retention"].get("outcomes",{}).items():
                print(f"  flat {cap} CPS: {outcomes(counts)}")
            for name, court in stats["courses"].items():
                counts = court["outcomes"]
                print(f"  {name}: {outcomes(counts)}"
                      f" | own void {court['own_void']}/{court['n']}"
                      f" | no recent impulse {court['no_recent_impulse_void']}/{court['n']}")
    archives = sorted((run/"archive").glob("round-*.pt"),key=lambda p:int(p.stem.split("-")[1]))
    if archives:
        print(f"Latest checkpoint {archives[-1]}")
    if finished:
        print(f"Finished ({finished['reason']}).")
    else:
        try:
            pid = int((run/"pid").read_text())
            os.kill(pid,0)
        except (FileNotFoundError, ProcessLookupError):
            print("Trainer process missing and no finished marker. Check the launch log.")
        else:
            status = "Graceful stop requested" if (run/"STOP").exists() else "Trainer running"
            print(f"{status} (PID {pid}).")


def outcomes(counts):
    return " ".join(f"{counts.get(key,0)}{symbol}" for key,symbol in
                    (("win","W"),("loss","L"),("draw","D"),("timeout","T")))


if __name__ == "__main__":
    main()
