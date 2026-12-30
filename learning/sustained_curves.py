"""Export every sustained V2 evaluation point and its aggregate behavior as CSV."""

import argparse
import csv
import json
from pathlib import Path
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    args = parser.parse_args()
    with (args.run / "evaluation.jsonl").open() as source:
        rows = [json.loads(line) for line in source]
    identity = ("lineage", "ticks", "wall_seconds", "stage", "bank", "mode", "complete")
    columns = sorted(set().union(*(r["result"] for r in rows)) - {"metrics"})
    counts = sorted(set().union(*(r["result"]["metrics"] for r in rows)))
    writer = csv.DictWriter(sys.stdout, fieldnames=[*identity, *columns, *(f"count_{key}" for key in counts)])
    writer.writeheader()
    for row in rows:
        values = {key: row.get(key) for key in identity}
        values.update({key: row["result"].get(key) for key in columns})
        values.update({f"count_{key}": row["result"]["metrics"].get(key, 0) for key in counts})
        writer.writerow(values)


if __name__ == "__main__":
    main()
