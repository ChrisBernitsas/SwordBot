"""Join a recorded round's client ticks and exact C03 handlers for video review."""

from argparse import ArgumentParser
from collections import defaultdict
from math import dist, hypot
import json
from pathlib import Path

from diagnostics.combat_integrity import align_outbound, bounds_distance, managed_events
from physics.movement import ClientMovement, FlatGround, MovementInput, step_movement
from physics.native_combat_replay import Probes
from physics.validate_duel import iter_trace


def client_round(path, round_id):
    active = False
    pending, ticks = [], []
    for row in align_outbound(managed_events(path)):
        kind = row["type"]
        if kind == "round_start":
            active = row["round"]["round_id"] == round_id
        elif kind in ("round_end", "round_stop"):
            active = False
        if not active:
            continue
        if kind == "tick":
            by_kind = {event["type"]: event for event in pending}
            start = by_kind.get("tick_start")
            if start and start["tick"] == row["tick"]:
                ticks.append((start, row, by_kind.get("policy_decision"), pending))
            pending = []
        else:
            pending.append(row)
    return ticks


def timeline(capture, round_id):
    human, bot = (client_round(capture / name, round_id)
                  for name in ("lunar-2.jsonl", "oneclient-2.jsonl"))
    if not human or not bot:
        raise ValueError("Both client traces must contain the round")
    server, reports = [], defaultdict(list)
    active = False
    for row in iter_trace(capture / "server.jsonl", 1, "shutdown"):
        if row["type"] == "round_start":
            active = row["round_id"] == round_id
        elif row["type"] == "round_end" and active:
            break
        if not active:
            continue
        server.append(row)
        if row["type"] == "move_end" and "reported_pos" in row:
            reports[row["player"], tuple(row["reported_pos"])].append(row)

    def summarize(sample):
        start, end, policy, events = sample
        own = end["me"]["id"]
        motion = start["jump_state"]["motion"]
        position = start["jump_state"]["position"]
        report = next((e for e in reversed(events) if e["type"] == "move_send"), {})
        matches = reports[own, tuple(report.get("reported_pos", ()))]
        match = min(matches, key=lambda e: abs(e["ms"] - report["ms"])) if matches else None
        exact = report.get("reported_pos", end["me"]["pos"])
        delta = [b - a for a, b in zip(position, exact, strict=True)]
        aim = start["aim"]
        picks = []
        for event in events:
            if event["type"] != "attack":
                continue
            cached = aim["cached"] or {}
            picks.append(dict(seq=event["seq"], target=event["target"],
                              lower=bounds_distance(aim, event["target"]),
                              cached=cached,
                              mixed_boundary_distance=dist(aim["eye"], cached["point"])
                              if "point" in cached else None))
        return dict(start=start, end=end, requested=policy["choices"] if policy else None,
                    events=[e for e in events if e["type"] not in ("tick_start", "policy_decision")],
                    position=exact, before_motion=motion, displacement=delta,
                    speed=hypot(delta[0], delta[2]), server_move=match, picks=picks)

    return {"human": [summarize(t) for t in human],
            "bot": [summarize(t) for t in bot], "server": server}


def movement_window(samples, first, last, native):
    """Free-run a quiet grounded-start span using observed key/yaw only."""
    selected = [row for row in samples if first <= row["end"]["tick"] <= last]
    if len(selected) != last - first + 1:
        raise ValueError("Movement replay requires consecutive client ticks")
    start = selected[0]["start"]
    if not start["jump_state"]["ground"]:
        raise ValueError("Movement replay requires a grounded start")
    initial = ClientMovement(tuple(start["jump_state"]["position"]), tuple(selected[0]["before_motion"]),
                             True, sprint_ticks=start["own_sprint_timer"],
                             sprint_flag=start["own_sprint"], sprint_speed=start["own_move_speed"] > .11)
    python = compiled = initial
    rows = []
    for row in selected:
        end = row["end"]
        if any(e["type"] in ("attack", "velocity", "explosion", "use_send", "release_send")
               for e in row["events"]) or end["me"]["blocking"]:
            raise ValueError("Movement replay requires a span without combat or item use")
        controls = MovementInput(*(end["keys"][k] for k in ("w", "s", "a", "d", "jump", "sprint", "sneak")))
        world, yaw = FlatGround(4.0), end["me"]["yaw"]
        python = step_movement(python, controls, world, yaw=yaw)
        compiled = native.travel(compiled, controls, world, yaw=yaw)
        rows.append(dict(tick=end["tick"], python_position_error=dist(row["position"], python.position),
                         native_position_error=dist(row["position"], compiled.position),
                         python_motion_error=dist(end["motion"], python.velocity),
                         native_motion_error=dist(end["motion"], compiled.velocity)))
    return rows


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("round", type=int)
    parser.add_argument("output", type=Path)
    parser.add_argument("--movement", type=int, nargs=2, metavar=("FIRST", "LAST"))
    parser.add_argument("--library", type=Path)
    args = parser.parse_args()
    result = timeline(args.capture, args.round)
    if args.movement:
        if not args.library:
            parser.error("--movement requires --library")
        result["movement_replay"] = movement_window(result["bot"], *args.movement, Probes(args.library))
    args.output.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
