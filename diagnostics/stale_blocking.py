"""Count live melee mitigation while a client has silently stopped sword use."""

from argparse import ArgumentParser
from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
import json
from pathlib import Path

from diagnostics.combat_integrity import align_outbound, managed_events
from physics.damage import mitigate_melee_damage
from physics.validate_duel import iter_trace


@dataclass
class SilentUse:
    start: int
    end: int | None
    start_seq: int
    tick: int


def silent_use_intervals(path):
    """Require observed active use, a C08, and no intervening C07 before the loss."""
    intervals = defaultdict(list)
    active = None
    previous_block, sent_use = False, False
    for row in align_outbound(managed_events(path)):
        kind = row["type"]
        if kind in ("round_start", "round_stop", "round_end", "end"):
            if active and intervals[active] and intervals[active][-1].end is None:
                intervals[active][-1].end = row["ms"]
            marker = row["round"] if kind == "round_start" else None
            active = (marker["session_id"], marker["round_id"], row.get("entity", -1)) if marker else None
            previous_block, sent_use = False, False
        if active is None:
            continue
        if kind in ("release_send", "use_send"):
            if intervals[active] and intervals[active][-1].end is None:
                intervals[active][-1].end = row["ms"]
            sent_use = kind == "use_send"
        elif kind == "tick":
            key = (*active[:2], row["me"]["id"])
            if active != key:
                active = key
            block = row["me"]["blocking"]
            if block:
                if intervals[active] and intervals[active][-1].end is None:
                    intervals[active][-1].end = row["ms"]
            elif previous_block and sent_use and row["health"] > 0:
                intervals[active].append(SilentUse(row["ms"], None, row["seq"], row["tick"]))
            previous_block = block
    return intervals


def totals(capture, margin):
    intervals = defaultdict(list)
    for path in (*sorted(capture.glob("lunar-*.jsonl")), *sorted(capture.glob("oneclient-*.jsonl"))):
        for key, rows in silent_use_intervals(path).items():
            intervals[key].extend(row for row in rows if row.end is not None and row.end >= row.start)
    for rows in intervals.values():
        rows.sort(key=lambda row: row.start)
    starts = {key: [row.start for row in rows] for key, rows in intervals.items()}
    counts = Counter()
    hits = []
    active = pending = None
    for row in iter_trace(capture / "server.jsonl", 1, "shutdown"):
        kind = row["type"]
        if kind == "round_start":
            active = row
        elif kind in ("round_end", "round_stop"):
            active = None
        if not active:
            continue
        if kind == "attack_begin":
            pending = row
            continue
        if kind != "attack_end" or pending is None:
            continue
        begin, pending = pending, None
        entity = row["target"]
        pre = next((s for s in begin["states"] if s["id"] == entity), None)
        post = next((s for s in row["states"] if s["id"] == entity), None)
        if pre is None or post is None or not pre["health"] > post["health"]:
            continue
        role = "bot" if entity == active["bot_entity"] else "human"
        counts[role, "accepted"] += 1
        if not pre["blocking"]:
            continue
        counts[role, "blocked"] += 1
        key = (active["session_id"], active["round_id"], entity)
        rows = intervals.get(key, [])
        i = bisect_right(starts.get(key, []), begin["ms"]) - 1
        if i < 0 or begin["ms"] > rows[i].end:
            continue
        window = rows[i]
        definite = window.start + margin <= begin["ms"] <= window.end - margin
        counts[role, "interior" if definite else "boundary"] += 1
        incoming = post["last_damage"]
        if 2 * pre["resistance"] > pre["max_resistance"]:
            incoming -= pre["last_damage"]
        blocked = mitigate_melee_damage(incoming, blocking=True, armor_points=pre["armor"])
        unblocked = mitigate_melee_damage(incoming, blocking=False, armor_points=pre["armor"])
        # Only infer a counterfactual when the ordinary armor result fits actual damage.
        saved = (min(pre["health"], unblocked) - min(pre["health"], blocked)
                 if abs(pre["health"] - post["health"] - min(pre["health"], blocked)) < 0.0001 else None)
        hits.append(dict(round=active["round_id"], role=role, seq=begin["seq"], ms=begin["ms"],
                         interior=definite, prevented_hp=saved, interval=asdict(window)))
    return dict(counts={f"{role}_{kind}": count for (role, kind), count in sorted(counts.items())},
                silent_intervals=sum(map(len, intervals.values())), hits=hits)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("captures", nargs="+", type=Path)
    parser.add_argument("--margin-ms", default=50, type=int)
    args = parser.parse_args()
    if args.margin_ms < 0:
        parser.error("--margin-ms must be nonnegative")
    print(json.dumps({str(path): totals(path, args.margin_ms) for path in args.captures}, indent=2))


if __name__ == "__main__":
    main()
