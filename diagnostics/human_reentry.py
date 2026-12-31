"""Reconstruct managed human disengagements from preserved client and server traces."""

import argparse
from bisect import bisect_left, bisect_right
from collections import Counter
import csv
from itertools import chain
import json
from math import atan2, cos, degrees, hypot, radians, sin
from pathlib import Path
import sys

from diagnostics.combat_analysis import state
from learning.human_reentry import wrap

ACCEPTED = ("fresh", "override")
CLIENT_EVENTS = {"tick", "tick_start", "input", "move_send", "attack", "swing_send",
                 "use_send", "release_send", "action", "velocity", "hurt", "health_receive", "track_relative", "track_absolute", "track_head",
                 "slot_send"}
TURN_LIMITS = (27, 45, 65, 90, 180)


def rounds(path, *, allow_incomplete=False):
    """Validate ordered raw rows and retain at most one round at a time."""
    start, part, previous, row = None, [], -1, None
    with path.open() as stream:
        for seq, line in enumerate(stream):
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                if allow_incomplete and row is not None and not line.endswith("\n"):
                    break
                raise
            if row["seq"] != seq or row["elapsed_ns"] < previous or row["type"] == "capture_error":
                raise ValueError(f"sequence or clock discontinuity at {path}:{seq + 1}")
            previous = row["elapsed_ns"]
            if row["type"] == "round_start":
                if start:
                    raise ValueError(f"nested round in {path}")
                start, part = row, []
            elif row["type"] == "round_end":
                marker = row.get("round", row)
                if not start and marker.get("result") == "aborted" and marker["duration_ms"] == 0:
                    continue
                if not start or marker["round_id"] != start.get("round", start)["round_id"]:
                    raise ValueError(f"unpaired round in {path}")
                yield start, part, row
                start = None
            elif start:
                part.append(row)
    if row is None or not allow_incomplete and (start or row["type"] != "end"):
        raise ValueError(f"incomplete trace {path}")


def geometry(a, b):
    dx, dz = b[0] - a[0], b[2] - a[2]
    return hypot(dx, dz), degrees(atan2(-dx, dz))


def excursions(frames):
    """All excursions after first contact, including brief and unfinished ones."""
    start, engaged = None, False
    for i, frame in enumerate(frames):
        if frame["gap"] <= 3.4:
            engaged = True
            if start is not None:
                yield start, i, True
                start = None
        elif engaged and frame["gap"] >= 4 and start is None:
            start = i
    if start is not None:
        yield start, len(frames) - 1, False


def client_ticks(rows, other):
    samples = []
    for row in rows:
        if row["type"] != "tick":
            continue
        me = row["me"]
        target = next((p for p in row["others"] if p["id"] == other), None)
        direction = error = gap = None
        if target:
            gap, yaw = geometry(me["pos"], target["pos"])
            error = wrap(yaw - me["yaw"])
            keys = row["keys"]
            direction = ((keys["w"] - keys["s"]) * cos(radians(error)) +
                         (keys["a"] - keys["d"]) * sin(radians(-error)))
        samples.append(dict(ms=row["ms"], seq=row["seq"], tick=row["tick"], me=me, target=target,
                            gap=gap, error=error, command_inward=direction, keys=row["keys"],
                            motion=row["motion"], health=row["health"], fall=row["fall"]))
    return samples


def describe(samples, events, hits, start, finish, reclosed):
    cut = [p for p in samples if start["ms"] <= p["ms"] <= finish["ms"]]
    active_away = [p for p in cut if p["command_inward"] is not None and p["command_inward"] < -.5]
    away_w = [p for p in active_away if p["keys"]["w"] and p["error"] is not None and abs(p["error"]) > 110]
    away_s = [p for p in active_away if p["keys"]["s"]]
    # Require contiguous sampled decisions so isolated held keys and missing ticks stay ambiguous.
    turn_run = any(b["tick"] == a["tick"] + 1 for a, b in zip(away_w, away_w[1:]))
    back_run = any(b["tick"] == a["tick"] + 1 for a, b in zip(away_s, away_s[1:]))
    track = [p["ms"] for p in events if p["type"] == "velocity"]
    context = [p for p in samples if start["ms"] - 250 <= p["ms"] <= finish["ms"] + 500]
    turns = [(wrap(b["me"]["yaw"] - a["me"]["yaw"]), b["me"]["pitch"] - a["me"]["pitch"])
             for a, b in zip(context, context[1:]) if b["tick"] == a["tick"] + 1]
    takeoffs = [b["ms"] for a, b in zip(context, context[1:]) if b["tick"] == a["tick"] + 1
                and a["me"]["ground"] and not b["me"]["ground"] and b["keys"]["jump"] and b["motion"][1] > 0]
    first = next((h for h in hits if h["kind"] in ACCEPTED), None)
    yaw_demand = {cap: sum(abs(y) > cap + 1e-4 for y, _ in turns) for cap in TURN_LIMITS}
    return dict(reclosed=reclosed, evidence=("turn_and_run" if turn_run else "backpedal" if back_run else
                "mixed_away_input" if active_away else "no_sampled_away_input"),
                away_samples=len(active_away), sprint_away=sum(p["me"]["sprinting"] for p in active_away),
                away_with_recent_velocity=sum((i := bisect_right(track, p["ms"])) > 0 and
                                              p["ms"] - track[i - 1] <= 250 for p in active_away),
                block_samples=sum(p["me"]["blocking"] for p in cut),
                takeoffs_ms=takeoffs, first_accepted=first["actor"] if first else None,
                first_critical=bool(first and first["critical_signature"]),
                damage_margin=sum((1 if h["actor"] == "human" else -1) * (h["hp_delta"] or 0)
                                  for h in hits if h["kind"] in ACCEPTED),
                yaw_demand=yaw_demand, max_yaw=max((abs(y) for y, _ in turns), default=0.),
                max_pitch=max((abs(p) for _, p in turns), default=0.))


def analyze(folder, *, analysis_path=None, capture_paths=None, allow_incomplete=False):
    with (analysis_path or folder / "analysis.jsonl").open() as stream:
        compact = list(map(json.loads, stream))
    paths = capture_paths or [[folder / f"{name}.jsonl"] for name in ("server", "lunar", "oneclient")]
    if allow_incomplete:
        compact = [r for r in compact if all(r["clients"].values())]
        keys = {(r["session"],r["round"]) for r in compact}

        def selected(role, client):
            for path in role:
                for start, data, end in rounds(path,allow_incomplete=client):
                    marker = start.get("round",start)
                    if (marker["session_id"],marker["round_id"]) in keys:
                        yield start,data,end

        traces = [selected(role,i>0) for i,role in enumerate(paths)]
    else:
        traces = [chain.from_iterable(rounds(path) for path in role) for role in paths]
    for report, server, human, bot in zip(compact, *traces, strict=True):
        start, rows, end = server
        round_id = start["round_id"]
        if any(clip[0]["round"]["round_id"] != round_id or
               clip[0]["round"]["session_id"] != start["session_id"] for clip in (human, bot)):
            raise ValueError("unaligned round markers")
        if report["round"] != round_id:
            raise ValueError("reanalyze combat before reconstructing")
        human_id, bot_id = start["human_entity"], start["bot_entity"]
        frames = [dict(tick=r["tick"], ms=r["ms"], seq=r["seq"], human=state(r, human_id),
                       bot=state(r, bot_id)) for r in rows if r["type"] == "tick_end"]
        for frame in frames:
            frame["gap"], _ = geometry(frame["human"]["pos"], frame["bot"]["pos"])
        samples = client_ticks(human[1], bot_id)
        bot_samples = client_ticks(bot[1], human_id)
        events = [r for r in human[1] if r["type"] in CLIENT_EVENTS - {"tick"}]
        bot_events = [r for r in bot[1] if r["type"] in CLIENT_EVENTS - {"tick"}]
        sample_times = [p["ms"] for p in samples]
        event_counts = Counter(r["type"] for r in human[1])
        spans = list(excursions(frames))
        # A lightly hysteretic geometry band is the denominator. Episodes are not labelled by who won.
        phases = []
        for number, (a, b, closed) in enumerate(spans, 1):
            first, last = frames[a], frames[b]
            next_start = frames[spans[number][0]]["ms"] if number < len(spans) else end["ms"]
            setup_ms = frames[max(0, a - 5)]["ms"]
            contact_end = min(next_start, last["ms"] + 500)
            hits = [h for h in report["attacks"] if last["ms"] - 50 <= h["ms"] < contact_end] if closed else []
            details = describe(samples, events, hits, first, last, closed)
            peak = max(frames[a:b + 1], key=lambda p: p["gap"])
            i = bisect_left(sample_times, setup_ms)
            j = bisect_right(sample_times, contact_end)
            # Estimate each player's contribution to net closure along the peak-to-contact line.
            dx, dz = (p - q for p, q in zip(peak["bot"]["pos"][::2], peak["human"]["pos"][::2]))
            closure = {}
            for role, data, direction in (("human", samples, 1), ("bot", bot_samples, -1)):
                x, z = (p - q for p, q in zip(last[role]["pos"][::2], peak[role]["pos"][::2]))
                approach = [p for p in data if peak["ms"] <= p["ms"] <= last["ms"] and p["gap"] is not None]
                closure[role] = dict(projection=direction * (x * dx + z * dz) / peak["gap"],
                                     ticks=len(approach),
                                     forward=sum(p["keys"]["w"] for p in approach),
                                     up=sum(p["me"]["pitch"] <= -15 for p in approach),
                                     grounded_jump_input=sum(p["keys"]["jump"] and p["me"]["ground"] for p in approach))
            phases.append(dict(number=number, exit=first["tick"], peak=peak["tick"], reentry=last["tick"] if closed else None,
                               exit_ms=first["ms"], peak_ms=peak["ms"], end_ms=last["ms"],
                               end_contact_ms=contact_end, ticks=b-a, peak_gap=peak["gap"], **details,
                               human_samples=[p["seq"] for p in samples[i:j]],
                               server_samples=[p["seq"] for p in frames[max(0, a-5):b+1]],
                               closure=closure, hit_handlers=[h["seq"] for h in hits]))
        visible = [p for p in samples if p["gap"] is not None]
        # Missing recorder visibility ends a continuous client distance segment.
        visible_spans = []
        begin = 0
        for i, p in enumerate(samples):
            if p["gap"] is None:
                visible_spans.extend((begin + a, begin + b, c) for a, b, c in excursions(samples[begin:i]))
                begin = i + 1
        visible_spans.extend((begin + a, begin + b, c) for a, b, c in excursions(samples[begin:]))
        alternate = [dict(exit_ms=samples[a]["ms"], end_ms=samples[b]["ms"], ticks=b-a, reclosed=c,
                          peak_gap=max(p["gap"] for p in samples[a:b+1]),
                          overlaps_server=any(p["exit_ms"] <= samples[b]["ms"] and
                                              p["end_ms"] >= samples[a]["ms"] for p in phases))
                     for a, b, c in visible_spans]
        # Include away-key runs outside the threshold detector (e.g. never got clear).
        away_runs = []
        for p in visible:
            if p["command_inward"] >= -.5:
                continue
            if away_runs and p["tick"] == away_runs[-1][-1]["tick"] + 1:
                away_runs[-1].append(p)
            else:
                away_runs.append([p])
        unmatched = [[p["seq"] for p in run] for run in away_runs if len(run) >= 2 and
                     not any(p["exit_ms"] <= run[-1]["ms"] and p["end_ms"] >= run[0]["ms"] for p in phases)]
        yield dict(round=round_id, opponent=report["opponent"], result=report["result"],
                   start_distance=report["distance"], anchors=[start, human[0], bot[0], end, human[2], bot[2]],
                   event_counts=event_counts, phases=phases, client_spans=alternate, unmatched_away=unmatched, server=frames, human=samples, bot=bot_samples,
                   human_events=events, bot_events=bot_events, attacks=report["attacks"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--scorecard", action="store_true", help="emit one CSV row per server excursion")
    parser.add_argument("--analysis", type=Path)
    parser.add_argument("--server", type=Path)
    parser.add_argument("--lunar", type=Path, action="append")
    parser.add_argument("--oneclient", type=Path, action="append")
    parser.add_argument("--allow-incomplete-clients", action="store_true")
    args = parser.parse_args()
    paths = None
    if args.server or args.lunar or args.oneclient:
        if not (args.server and args.lunar and args.oneclient):
            parser.error("segmented captures require all three roles")
        paths = [[args.server], args.lunar, args.oneclient]
    fields = ("number", "exit", "peak", "reentry", "ticks", "peak_gap", "reclosed", "evidence",
              "away_samples", "sprint_away", "away_with_recent_velocity", "block_samples", "first_accepted",
              "first_critical", "damage_margin", "max_yaw", "max_pitch", "hit_handlers")
    writer = csv.writer(sys.stdout)
    if args.scorecard:
        writer.writerow(("round", "opponent", "result", *fields))
    for row in analyze(args.capture, analysis_path=args.analysis, capture_paths=paths,
                       allow_incomplete=args.allow_incomplete_clients):
        if args.scorecard:
            for item in row["phases"]:
                writer.writerow((row["round"], row["opponent"], row["result"], *(item[k] for k in fields)))
        else:
            print(json.dumps(row, separators=(",", ":")))


if __name__ == "__main__":
    main()
