"""Show the latest completed resident updates and dual-profile evaluation cells."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
from statistics import median
from time import sleep


def rows(path):
    if path.exists():
        with path.open() as stream:
            for line in stream:
                if line.endswith("\n"):
                    yield json.loads(line)


def render(run):
    if not (run / "config.json").exists():
        return f"Waiting for {run}/config.json"
    config = json.loads((run / "config.json").read_text())
    progress = list(rows(run / "progress.jsonl"))
    latest = {r["lineage"]:r for r in progress if r["kind"] == "update"}
    rounds = [r for r in progress if r["kind"] == "round"]
    final = next((r for r in reversed(progress) if r["kind"] == "finished"), None)
    state = f"Finished ({final['reason']})" if final and "reason" in final else "Finished" if final else "Latest saved progress"
    elapsed = (final or (rounds[-1] if rounds else {})).get("seconds", 0)
    lines = [f"{state} | elapsed {elapsed/3600:.2f}h of {config['seconds']/3600:g}h | "
             f"{config.get('profile', 'vanilla')} | round {len(rounds)}"]
    if rounds:
        decisions = sum(r["cumulative_decisions"] for r in latest.values())
        lines.append(f"{decisions/elapsed:,.0f} learner decisions/s wall | "
                     f"{median(r['ticks_per_second'] for r in rounds[-20:]):,.0f} server ticks/s active")
    for label in "AB":
        row = latest.get(label, {})
        lines.append(f"{label}  {row.get('cumulative_decisions', 0):>15,} added decisions  "
                     f"{row.get('ticks',config['initial_ticks'][label]):>15,} cumulative server ticks")
    groups = defaultdict(dict)
    summary = run / "evaluation-summary.jsonl"
    for row in rows(summary if summary.exists() else run / "evaluation.jsonl"):
        key = (row["iteration"], row.get("profile", "vanilla"), row.get("court", "flat"))
        groups[key][row['lineage'], row['cap'], row['sampled'], row['rival']] = row
    if groups:
        lines.extend(("", "Last completed evaluations | half-credit score and W/L/D/T/C"))
        for profile, court in sorted({key[1:] for key in groups}):
            matching = [(key[0], group) for key, group in groups.items() if key[1:] == (profile, court)]
            expected = (config.get("evaluation_cells_per_profile") if court == "flat" else
                        config.get("evaluation_cells_by_court", {}).get(court))
            expected = expected or max(len(group) for _, group in matching)
            complete = [(iteration, group) for iteration, group in matching if len(group) == expected]
            if not complete:
                continue
            iteration, group = max(complete, key=lambda pair: pair[0])
            for label in "AB":
                for sampled in (True, False):
                    records = [r for (p, _, mode, _), r in group.items() if p == label and mode == sampled]
                    w, l, d, t, c = (sum(r.get(name, 0) for r in records)
                                      for name in ("wins", "losses", "draws", "timeouts", "truncated"))
                    scored = w+l+d+t
                    score = f"{(w+.5*(d+t))/scored:6.1%}" if scored else "   n/a"
                    lines.append(f"{profile}/{court:8} {iteration:5} {label} {'sampled' if sampled else 'greedy':7}  "
                                 f"{score}  {w}/{l}/{d}/{t}/{c}")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--watch", type=float, default=0)
    args = parser.parse_args()
    while True:
        print(render(args.run), flush=True)
        if args.watch <= 0:
            break
        sleep(args.watch)


if __name__ == "__main__":
    main()
