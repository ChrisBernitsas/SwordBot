"""Read-only terminal dashboard for a sustained V2 progress log."""

import argparse
from collections import defaultdict, deque
import json
from pathlib import Path
from statistics import mean
import sys
from time import sleep


def outcomes(result):
    count = result["n"]
    wins = round(count * result["win"])
    timeouts = round(count * result["timeouts"])
    return wins, count - wins - timeouts, timeouts


def duration(seconds):
    hours, minutes = divmod(round(seconds / 60), 60)
    return f"{hours}h {minutes:02d}m"


class Progress:
    def __init__(self):
        self.latest = {}
        self.updates = defaultdict(lambda: deque(maxlen=20))
        self.evaluations = {}
        self.wall = 0.
        self.start_wall = 0.
        self.start_ticks = {}
        self.resumed = False
        self.status = "waiting for first log row"

    def read(self, stream):
        while True:
            offset = stream.tell()
            line = stream.readline()
            if not line.endswith(b"\n"):
                stream.seek(offset)
                return
            self.ingest(json.loads(line))

    def ingest(self, row):
        kind = row["kind"]
        self.wall = row["wall_seconds"]
        if kind == "resumed":
            self.start_wall = self.wall
            self.start_ticks = {name: r["ticks"] for name, r in self.latest.items()}
            self.updates.clear()
            self.status = "running"
            self.resumed = True
        lineage = row.get("lineage")
        if lineage and row.get("updates") is not None:
            self.latest[lineage] = row
        if kind == "update":
            self.updates[lineage].append(row)
            self.status = "running"
        elif kind == "evaluation":
            key = lineage, row["bank"], row["mode"]
            if row.get("complete", True):
                self.evaluations[key] = row
        elif kind == "finished":
            self.status = f"finished ({row['reason']})"

    def render(self):
        elapsed = max(0., self.wall-self.start_wall)
        new_ticks = sum(row["ticks"]-self.start_ticks.get(name, 0) for name, row in self.latest.items())
        overall = f"{new_ticks/elapsed:,.0f} ticks/s wall" if elapsed else "rate pending"
        segment = f" | this segment {duration(elapsed)}, {overall}" if self.resumed else f" | {overall}"
        lines = [f"{self.status} | cumulative {duration(self.wall)}{segment}",
                 "", "Lineage        Ticks   Updates  Stage       Recent active rate   Recent rollout W/L/T"]
        for name, row in sorted(self.latest.items()):
            recent = self.updates[name]
            if recent:
                rate = mean(r["rollout_ticks_per_second"] for r in recent)
                outcome = "/".join(str(sum(counts)) for counts in zip(
                    *(outcomes(r["result"]) for r in recent), strict=True))
                rate_text = f"{rate:>10,.0f} ticks/s"
            else:
                rate_text, outcome = "—", "—"
            lines.append(f"{name:11} {row['ticks']:>11,} {row['updates']:>9,}  {row['stage']:10} "
                         f"{rate_text:>19}   {outcome}")

        lines.extend(("", "Latest completed evaluations (half-credit score and outright counts)"))
        for name in sorted(self.latest):
            rows = [r for (lineage, bank, _), r in self.evaluations.items()
                    if name == lineage and bank in ("crossed", "retention", "B-73907")]
            for row in sorted(rows, key=lambda r: (-r["ticks"], r["bank"], r["mode"])):
                result = row["result"]
                wins, losses, timeouts = outcomes(result)
                lines.append(f"{name}  {row['ticks']/1e6:6.2f}M  {row['bank']:24} {row['mode']:7}  "
                             f"{result['score']:6.1%}  {wins:>3} W {losses:>3} L {timeouts:>3} T")
        return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--watch", type=float, metavar="SECONDS")
    args = parser.parse_args()
    if args.watch is not None and args.watch <= 0:
        parser.error("--watch must be positive")
    progress = Progress()
    try:
        with (args.run / "progress.jsonl").open("rb") as stream:
            while True:
                progress.read(stream)
                if args.watch and sys.stdout.isatty():
                    print("\033[2J\033[H", end="")
                print(progress.render(), flush=True)
                if not args.watch or progress.status.startswith("finished"):
                    break
                sleep(args.watch)
    except KeyboardInterrupt:
        return


if __name__ == "__main__":
    main()
