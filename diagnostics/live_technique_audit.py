"""Describe client input sequences and authoritative hit chains in complete round windows."""

import argparse
from bisect import bisect_right
from collections import Counter
import csv
import json
from pathlib import Path

from diagnostics.combat_analysis import capture_index


def scan(round_row, side, entry):
    events, bounds = entry
    lo, hi = (bounds.get(kind) for kind in ("round_start", "round_end"))
    result = Counter()
    if not lo or not hi:
        return result
    result["rounds"] = 1
    ticks = [row for row in events[lo["seq"]:hi["seq"]] if row["type"] == "tick"]
    ends = [row["seq"] for row in ticks]
    for tick in ticks:
        keys = tick["keys"]
        result.update(ticks=1, lateral=keys["a"] or keys["d"], forward=keys["w"],
                      back=keys["s"], sneak=keys["sneak"], block=tick["me"]["blocking"])

    last_side, last_tick, chain = None, None, 0
    attacks = sorted(round_row["attacks"], key=lambda row: row["seq"])
    for hit in attacks:
        accepted = hit["kind"] in ("fresh", "override")
        who = hit["actor"]
        if accepted:
            if last_side == who and hit["tick"] - last_tick <= 20:
                chain += 1
            else:
                if last_side == side:
                    result[f"chain_{min(chain, 5)}"] += 1
                if who == side and last_side is not None and chain >= 2 and hit["tick"] - last_tick <= 20:
                    result["interrupted_chain"] += 1
                chain = 1
            last_side, last_tick = who, hit["tick"]
        seq = hit["client_seq"]
        if who != side or seq is None:
            continue
        i = bisect_right(ends, seq)
        if not 0 < i < len(ticks) - 1 or not lo["seq"] < seq < hi["seq"]:
            continue
        previous, current, after = ticks[i-1:i+2]
        if (current["tick"] != previous["tick"] + 1 or after["tick"] != current["tick"] + 1):
            continue
        before, during, next_keys = (r["keys"] for r in (previous, current, after))
        prefix = "accepted" if accepted else "unaccepted"
        result.update({
            prefix: 1,
            f"{prefix}_w_release_return": before["w"] and not during["w"] and next_keys["w"],
            f"{prefix}_s_after": not before["s"] and (during["s"] or next_keys["s"]),
            f"{prefix}_sneak_after": not before["sneak"] and (during["sneak"] or next_keys["sneak"]),
            f"{prefix}_starts_block": not previous["me"]["blocking"] and
                (current["me"]["blocking"] or after["me"]["blocking"]),
        })
    if last_side == side:
        result[f"chain_{min(chain, 5)}"] += 1
    return result


def excursions(folder, rows):
    attacks = {r["round"]: {h["seq"]: h for h in r["attacks"]} for r in rows}
    counts = Counter()
    with (folder / "excursions.csv").open() as stream:
        for episode in csv.DictReader(stream):
            if episode["reclosed"] != "True" or episode["evidence"] not in ("backpedal", "turn_and_run"):
                continue
            handles = attacks[int(episode["round"])]
            hits = [handles[seq] for seq in json.loads(episode["hit_handlers"]) if seq in handles]
            human_critical = any(h["actor"] == "human" and h["critical_signature"]
                                 and h["kind"] in ("fresh", "override") for h in hits)
            reply = sum(h["actor"] == "bot" and h["kind"] in ("fresh", "override") for h in hits)
            counts[(episode["evidence"], human_critical, reply, float(episode["damage_margin"]) > 0)] += 1
    return [dict(exit=k[0], human_critical=k[1], accepted_replies=k[2], positive_margin=k[3], n=n)
            for k, n in sorted(counts.items())]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    args = p.parse_args()
    captures = {side: capture_index([args.folder / "raw" / f"{name}.jsonl"], allow_incomplete=True)
                for side, name in (("human", "lunar"), ("bot", "oneclient"))}
    with (args.folder / "rounds.jsonl").open() as stream:
        rows = list(map(json.loads, stream))
    output = {side: Counter() for side in captures}
    for r in rows:
        key = (r["session"], r["round"])
        if r["result"] == "aborted" or not all(key in capture for capture in captures.values()):
            continue
        for side, capture in captures.items():
            output[side].update(scan(r, side, capture[key]))
    print(json.dumps(dict(controls=output, excursions=excursions(args.folder, rows)), indent=2))


if __name__ == "__main__":
    main()
