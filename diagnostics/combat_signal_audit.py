"""Measure archived swing visibility and ground/jump context around S12 receipts."""

import argparse
from bisect import bisect_left, bisect_right
from collections import Counter
from math import hypot
from pathlib import Path
import json
from statistics import median

from diagnostics.human_reentry import rounds
from physics.validate_duel import read_trace

WINDOW_MS = 100


def measures(folder, name):
    counts = Counter()
    leads = []
    for start, rows, _ in rounds(folder / f"{name}.jsonl"):
        own = start["round"]["human_entity" if name == "lunar" else "bot_entity"]
        ticks = [e for e in rows if e["type"] == "tick"]
        starts = {e["tick"]: e["seq"] for e in rows if e["type"] == "tick_start"}
        indices = [e["seq"] for e in ticks]
        wires = [e for e in rows if e["type"] == "velocity" and e["id"] == own]
        wire_seqs = [e["seq"] for e in wires]
        swing_rows = [e for e in rows if e["type"] == "swing_receive" and e["id"] != own]
        counts["incoming_S0B_rows"] += len(swing_rows)
        rises, close_rises, previous, previous_progress = [], [], False, None
        had_track = False
        for tick in ticks:
            other = next((p for p in tick["others"] if p["id"] != own), None)
            if other is None:
                had_track = False
                continue
            current = other["swinging"]
            progress = other.get("swingProgress")
            restarted = current and previous and progress is not None and previous_progress is not None and progress < previous_progress
            if had_track and current and (not previous or restarted):
                rises.append(tick)
                if hypot(*(a - b for a, b in zip(tick["me"]["pos"][::2], other["pos"][::2], strict=True))) <= 3.6:
                    close_rises.append(tick)
            previous, previous_progress, had_track = current, progress, True
        seqs = [e["seq"] for e in rises]
        counts["visible_swing_rises"] += len(rises)
        counts["near_visible_swing_rises"] += len(close_rises)
        for swing in close_rises:
            idx = bisect_right(wire_seqs, swing["seq"])
            if idx < len(wires) and wires[idx]["ms"] - swing["ms"] <= WINDOW_MS:
                counts["near_rises_followed_by_S12_100ms"] += 1
        for wire in wires:
            counts["self_S12"] += 1
            i = bisect_right(indices, wire["seq"])
            j = bisect_left(seqs, wire["seq"]) - 1
            if j >= 0 and wire["ms"] - rises[j]["ms"] <= WINDOW_MS:
                counts["S12_with_prior_visible_swing_100ms"] += 1
                leads.append(wire["ms"] - rises[j]["ms"])
                if i > 0 and ticks[i - 1]["tick"] > rises[j]["tick"]:
                    counts["S12_with_prior_visible_swing_and_extra_boundary"] += 1
            if 0 < i < len(ticks):
                if starts.get(ticks[i]["tick"], -1) > wire["seq"]:
                    counts["S12_before_following_start"] += 1
                    if ticks[i - 1]["me"]["ground"]:
                        counts["S12_prior_end_grounded_before_following_start"] += 1
                        if ticks[i]["keys"]["jump"]:
                            counts["grounded_S12_jump_held_next_tick"] += 1
                            if not ticks[i]["me"]["ground"] and ticks[i]["motion"][1] > 0:
                                counts["grounded_S12_jump_held_then_rise"] += 1
                else:
                    counts["S12_after_following_start"] += 1
    return dict(client=name, counts=dict(counts), prior_visible_swing_lead_ms=(None if not leads else
                dict(minimum=min(leads), median=median(leads), maximum=max(leads))))


def lab(folder):
    """Bracket receiver-side wire lead by real START callbacks from the same trace."""
    rows = read_trace(folder / "lunar-main.jsonl", 2, "manual")
    with (folder / "stimulus.jsonl").open() as stream:
        config, *records = map(json.loads, stream)
    if rows[0]["me"] != config["target"]:
        raise ValueError("victim capture does not match the stimulus")
    windows = {}
    for r in records:
        windows.setdefault(r["trial"], {}).update(r)
    for number, trial in windows.items():
        if "start_ms" not in trial or "end_ms" not in trial:
            continue
        section = [r for r in rows if trial["start_ms"] <= r["ms"] <= trial["end_ms"]]
        starts = [r["seq"] for r in section if r["type"] == "tick_start"]
        swings = [r for r in section if r["type"] == "swing_receive" and r["id"] == config["attacker"]]
        velocities = [r for r in section if r["type"] == "velocity" and r["id"] == config["target"]]
        evidence = []
        for v in velocities:
            prior = [s for s in swings if s["seq"] < v["seq"]]
            if prior:
                first = prior[0]
                evidence.append(dict(velocity_seq=v["seq"], earliest_swing_seq=first["seq"],
                    lead_ms=(v["elapsed_ns"] - first["elapsed_ns"]) / 1e6,
                    starts_between=bisect_left(starts, v["seq"])-bisect_right(starts, first["seq"])))
            else:
                evidence.append(dict(velocity_seq=v["seq"], earliest_swing_seq=None))
        yield dict(trial=number, case=trial["case"], pick=trial["pick"], swings=len(swings), velocity=evidence)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("captures", type=Path, nargs="*")
    parser.add_argument("--lab", type=Path, help="score a native click experiment with S0B instrumentation")
    args = parser.parse_args()
    if not args.captures and args.lab is None:
        parser.error("provide a managed capture or --lab folder")
    if args.lab:
        for row in lab(args.lab):
            print(json.dumps(row))
    for capture in args.captures:
        for name in ("lunar", "oneclient"):
            print(json.dumps(dict(capture=capture.name, **measures(capture, name))))


if __name__ == "__main__":
    main()
