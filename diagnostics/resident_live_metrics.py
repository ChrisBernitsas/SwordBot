"""Summarize live round conditions and objective, packet and input measures."""

import argparse
from collections import Counter, defaultdict
import csv
from pathlib import Path

from diagnostics.live_session_review import metadata, recorded_cadence, rows, summarize_fight


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    args = parser.parse_args()
    groups = defaultdict(list)
    meta = metadata(args.folder/"raw/server.jsonl")
    for row in rows(args.folder/"rounds.jsonl"):
        m = meta[row["round"]]
        group = (m["opponent"],m["bot_cps"],m["distance"],
                 *(ms for role in ("human","bot") for ms in m["latency_ms"][role]),
                 *(m["kits"][role]["name"] for role in ("human","bot")))
        groups[group].append(row)
    with (args.folder/"live-cells.csv").open("w") as out:
        fields = ("alias","bot_cap","distance","human_out","human_in","bot_out","bot_in","human_kit","bot_kit",
                  "human_wins","human_losses","draws","aborts","human_cps","bot_cps","human_damage_per_click",
                  "bot_damage_per_click","human_accepted_per_click","bot_accepted_per_click")
        writer = csv.writer(out)
        writer.writerow(fields)
        for group, section in sorted(groups.items()):
            results = Counter(r["result"] for r in section)
            counters = []
            for role in ("human","bot"):
                count = Counter()
                for r in section:
                    if all(r["clients"].values()) and r["result"]!="aborted":
                        count.update(summarize_fight(r,role))
                counters.append(count)
            rate = lambda a,b: [c[a]/c[b] if c[b] else None for c in counters]
            writer.writerow((*group,*(results[k] for k in ("win","loss","draw","aborted")),
                             *(None if r is None else r*1000 for r in rate("clicks","duration_ms")),
                             *rate("damage","clicks"),*rate("accepted","clicks")))
    print(dict(recorded_cadence(args.folder/"raw/oneclient.jsonl")))


if __name__ == "__main__":
    main()
