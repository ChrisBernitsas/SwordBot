"""Score client-visible tracking from localhost packet traces and free replays."""

import argparse
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from dataclasses import replace
import math
from pathlib import Path
from statistics import median

from physics.duel import ServerState
from physics.geometry import Bounds, player_bounds
from physics.movement import ClientMovement, FlatGround, step_movement
from physics.targeting import ClientTarget, ClientView, PickKind, intersect_segment, look_vector, pick_player
from physics.trace_timing import packet_pairs, timing_details
from physics.tracking import RemoteHead, RemotePlayer, RemotePose, angle_wire, position_from_wire, position_wire
from physics.validate_duel import action, by_id, damage_state, read_trace, replay, weapon


def distribution(values):
    """Median, RMS, empirical nearest-rank tails and maximum."""
    ordered = sorted(values)
    def percentile(fraction):
        return ordered[math.ceil(fraction * len(ordered)) - 1]
    return (median(ordered), math.sqrt(sum(x * x for x in ordered) / len(ordered)),
            percentile(.95), percentile(.99), ordered[-1])


def angle_error(a, b):
    return abs((a - b + 180) % 360 - 180)


def position_errors(actual, predicted, observer):
    dx, dy, dz = (b - a for a, b in zip(actual, predicted))
    x, _, z = (a - b for a, b in zip(actual, observer))
    separation = math.hypot(x, z)
    radial = abs((dx * x + dz * z) / separation) if separation else 0
    lateral = abs((dz * x - dx * z) / separation) if separation else 0
    return dict(position=math.hypot(dx, dy, dz), horizontal=math.hypot(dx, dz),
                vertical=abs(dy), radial=radial, lateral=lateral)


def target_switches(own, actual, predicted, floor_height=4):
    """Hold the observed END aim fixed and change only the target's feet."""
    view = ClientView(tuple(own["pos"]), own["headYaw"], own["pitch"])
    bounds = player_bounds(tuple(actual))
    picks = [pick_player(view, ClientTarget(0, box), floor_height=floor_height)
             for box in (bounds, player_bounds(tuple(predicted)))]
    hits = [pick.kind is PickKind.ENTITY for pick in picks]
    ray = look_vector(view.head_yaw, view.pitch)
    end = tuple(p + 4.5 * d for p, d in zip(view.eyes, ray))
    face = intersect_segment(bounds.expanded(.1), view.eyes, end)
    near_reach = face is not None and abs(math.dist(view.eyes, face) - 3) <= .15
    # Compare expanded/contracted real boxes over the same reach-limited ray.
    # This is a sensitivity band, including corners close to the reach sphere.
    inner = Bounds(tuple(p + .1 for p in bounds.minimum), tuple(p - .1 for p in bounds.maximum))
    edge_hits = [pick_player(view, ClientTarget(0, box), floor_height=floor_height).kind is PickKind.ENTITY
                 for box in (bounds.expanded(.1), inner)]
    return hits, near_reach, edge_hits[0] != edge_hits[1]


def score(label, errors):
    for name, values in sorted(errors.items()):
        if values:
            print(f"{label} {name} n={len(values)} median/RMS/p95/p99/max = "
                  + " ".join(f"{v:.7g}" for v in distribution(values)))


def assess_target(counts, label, own, actual, predicted):
    (a, b), near, edge = target_switches(own, actual, predicted)
    counts[label, "samples"] += 1
    counts[label, "flips"] += a != b
    counts[label, "near reach"] += near
    counts[label, "near reach flips"] += near and a != b
    counts[label, "near hitbox"] += edge
    counts[label, "near hitbox flips"] += edge and a != b


def print_counts(counts):
    for (label, key), count in counts.items():
        print(f"{label} {key} = {count}")


def apply_packet(remote, row, look=None):
    kind = row["type"]
    if kind == "track_head":
        remote.apply_head(RemoteHead(row["yaw"]))
    else:
        absolute = kind == "track_absolute"
        remote.apply_pose(RemotePose(tuple(row["position" if absolute else "delta"]),
                                     look, row["ground"], absolute))


def receive_replay(client, state, initial, *, one_tick_late=False, retain_look_target=False):
    """Seed once at a settled tracked snapshot, then apply received packets."""
    remote = RemotePlayer(state)
    remote.view = replace(remote.view, yaw=initial["yaw"], pitch=initial["pitch"],
                          head_yaw=initial["headYaw"])
    look_target = angle_wire(initial["yaw"]), angle_wire(initial["pitch"])
    pending, ready = [], []
    start = None
    for row in client:
        kind = row["type"]
        if kind.startswith("track_"):
            if row["id"] == initial["id"]:
                pending.append(row)
        elif kind == "tick_start" and not one_tick_late:
            ready, pending = pending, []
            start = row
        elif kind == "tick":
            if row["tick"] == 0:
                ready, pending = [], []
                continue
            for packet in ready:
                look = packet.get("look")
                if look is not None:
                    look_target = look
                apply_packet(remote, packet, look_target if retain_look_target else look)
            remote.tick()
            opponent = next((p for p in row["others"] if p["id"] == initial["id"]), None)
            if opponent is not None:
                yield row, opponent, remote.view, remote.wire, ready, start
            if one_tick_late:
                ready, pending = pending, []


def measure(client, server, *, one_tick_late=False):
    first = next(r for r in client if r["type"] == "tick")
    initial, = first["others"]
    ids = initial["id"]
    states = [r for r in server if r["type"] == "tick_end"]
    times = [r["ms"] for r in states]
    base = by_id(states[bisect_right(times, first["ms"]) - 1])[ids]
    seed = ServerState(tuple(initial["pos"]), tuple(base["motion"]), initial["ground"],
                       initial["yaw"], initial["pitch"], initial["sprinting"], base["fall"],
                       weapon(base["item"]), damage_state(base), 0, head_yaw=initial["headYaw"])
    # Initialization takes client-visible yaw exactly. An in-flight interpolation
    # at the first row would require an earlier settled anchor.
    errors = defaultdict(lambda: defaultdict(list))
    counts = Counter()
    mode = "one tick late" if one_tick_late else "as received"
    for local, actual, predicted, wire, packets, start in receive_replay(
            client, seed, initial, one_tick_late=one_tick_late):
        index = bisect_right(times, local["ms"]) - 1
        same_time = by_id(states[index])[ids]
        recent = by_id(states[index - 3])[ids]
        active = not same_time["ground"] or same_time["pos"] != recent["pos"]
        references = {
            mode: predicted.feet,
            "latest wire without interpolation": position_from_wire(wire),
            "last server END": same_time["pos"],
        }
        for label, feet in references.items():
            for name, value in position_errors(actual["pos"], feet, local["me"]["pos"]).items():
                errors[label][name].append(value)
                if active:
                    errors[label][f"active {name}"].append(value)
            if one_tick_late and label != mode:
                continue
            assess_target(counts, label, local["me"], actual["pos"], feet)
        for name, a, b in (("body yaw", actual["yaw"], predicted.yaw),
                           ("head yaw", actual["headYaw"], predicted.head_yaw),
                           ("pitch", actual["pitch"], predicted.pitch)):
            errors[mode][name].append(angle_error(a, b))
        counts[mode, "ground mismatches"] += actual["ground"] != predicted.on_ground
        if start and packets:
            errors["tap → START ms"]["pose/head"].extend(
                (start["elapsed_ns"] - r["elapsed_ns"]) / 1e6 for r in packets)
    if not one_tick_late:
        for _, actual, predicted, _, _, _ in receive_replay(client, seed, initial, retain_look_target=True):
            errors["retain pose look target"]["body yaw"].append(angle_error(actual["yaw"], predicted.yaw))
            errors["retain pose look target"]["pitch"].append(angle_error(actual["pitch"], predicted.pitch))
    for label, values in errors.items():
        if not one_tick_late or label == mode:
            score(label, values)
    print_counts(counts)


def tracker_cadence(client, server):
    """Compare receipts with nearby server END snapshots, using host wall time."""
    first = next(r for r in client if r["type"] == "tick")
    initial, = first["others"]
    ticks = [r for r in server if r["type"] == "tick_end"]
    times = [r["ms"] for r in ticks]
    wire, ground = position_wire(initial["pos"]), initial["ground"]
    errors = defaultdict(list)
    intervals = Counter()
    heartbeat_phase = Counter()
    last_pose_tick = None
    transitions = []
    floor_mismatches = []
    matches = comparisons = 0
    for row in client:
        kind = row["type"]
        if kind not in ("track_relative", "track_absolute") or row["id"] != initial["id"]:
            continue
        index = bisect_left(times, row["ms"])
        nearest = min(ticks[max(0, index - 1):index + 1], key=lambda r: abs(r["ms"] - row["ms"]))
        tick = nearest["tick"]
        measured = by_id(nearest)[initial["id"]]
        errors["absolute receipt − closest END (ms)"].append(abs(row["ms"] - nearest["ms"]))
        if last_pose_tick is not None:
            intervals[tick - last_pose_tick] += 1
        last_pose_tick = tick
        if kind == "track_absolute":
            wire = tuple(row["position"])
        else:
            delta = row["delta"]
            wire = tuple(a + b for a, b in zip(wire, delta))
            if not any(delta) and "look" not in row:
                heartbeat_phase[tick % 60] += 1
        if kind == "track_absolute" or any(row["delta"]):
            comparisons += 1
            if wire == position_wire(measured["pos"]):
                matches += 1
                errors["matched coordinate quantization (blocks)"].append(
                    math.dist(measured["pos"], position_from_wire(wire)))
            else:
                floor_mismatches.append((tick, wire, position_wire(measured["pos"])))
        if ground != row["ground"]:
            transitions.append((tick, row["ground"], kind, measured["ground"] == row["ground"]))
            ground = row["ground"]
    score("cadence", errors)
    print("pose separation (server ticks)", dict(sorted(intervals.items())))
    print("zero-displacement heartbeat phase (server tick mod 60)", dict(sorted(heartbeat_phase.items())))
    print(f"movement/absolute position floors match closest END: {matches}/{comparisons}")
    print("floor mismatches (nearest END tick, decoded wire, server floor)", floor_mismatches)
    print("ground transitions (nearest END tick, grounded, packet, END agrees)", transitions)


def jump_and_queue_summary(client, server):
    pairs = packet_pairs(client, server, outbound=True)
    move_handlers = Counter(remote["tick"] for kind, _, remote in pairs or () if kind == "move")
    if not move_handlers:
        raise ValueError("expected a contiguous client movement packet stream")
    first, last = min(move_handlers), max(move_handlers)
    histogram = Counter(move_handlers[t] for t in range(first, last + 1))
    print("move handlers per server tick (over contiguous paired span)", dict(sorted(histogram.items())))
    previous = None
    transitions = []
    for local in client:
        if local["type"] != "tick":
            continue
        ground = local["me"]["ground"]
        if previous is not None and ground != previous:
            transitions.append((local["tick"], ground, local["keys"]["jump"]))
        previous = ground
    print("local ground transitions (client END tick, grounded, jump sampled)", transitions)


def movement_sprint_probe(client, anchor, count):
    """Test a wire-derived sprint-start input separately from free duel replay."""
    ticks = {r["tick"]: r for r in client if r["type"] == "tick"}
    first, last = ticks[anchor], ticks[anchor + count]
    starts = {
        r["seq"] for r in client[first["seq"]:last["seq"]]
        if r["type"] == "action" and r["action"] == "START_SPRINTING"
    }
    for use_wire in (False, True):
        state = ClientMovement(tuple(first["me"]["pos"]), tuple(first["motion"]),
                               first["me"]["ground"])
        errors = defaultdict(list)
        for tick in range(anchor + 1, anchor + count + 1):
            row = ticks[tick]
            intent = action(row, (), 0, "key", mapped_client=True)
            controls = intent.movement
            if use_wire and any(ticks[tick - 1]["seq"] < seq < row["seq"] for seq in starts):
                controls = replace(controls, sprint=True)
            state = step_movement(state, controls, FlatGround(4), yaw=intent.yaw)
            errors["position"].append(math.dist(state.position, row["me"]["pos"]))
        score(f"isolated movement, sprint from {'wire starts' if use_wire else 'sampled key'}", errors)


def measure_free(server, clients, windows, *, attack_source="wire", block_source="key"):
    for mapped in (False, True):
        errors = defaultdict(list)
        counts = Counter()
        handler_mismatches = handler_ticks = 0

        def sample(label, own, actual, predicted):
            for name, value in position_errors(actual["pos"], predicted.feet, own["me"]["pos"]).items():
                errors[name].append(value)
                errors[f"{label} {name}"].append(value)
            assess_target(counts, label, own["me"], actual["pos"], predicted.feet)

        for *after, ticks in windows:
            metrics, _, _ = replay(server, clients, after, ticks, 4, 0, block_source,
                                   attack_source=attack_source, mapped_client=mapped,
                                   observation_sample=sample)
            key = "ordered attack and move handlers per tick"
            handler_mismatches += metrics.flags[key]
            handler_ticks += metrics.counts[key]
        label = "free mapped" if mapped else "free legacy"
        score(label, errors)
        print_counts(counts)
        print(f"{label} handler mismatches = {handler_mismatches}/{handler_ticks}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--windows", choices=("first", "followup", "tracker"))
    args = parser.parse_args()
    server = read_trace(args.directory / "server.jsonl", 1, "shutdown")
    names = ("lunar-main", "oneclient-alt")
    clients = tuple(read_trace(args.directory / f"{name}.jsonl", 2, "manual") for name in names)
    if args.windows in ("first", "followup"):
        from physics.fidelity_check import FIRST, FOLLOWUP
        if args.windows == "first":
            measure_free(server, clients, FIRST)
        else:
            measure_free(server, clients, FOLLOWUP, attack_source="edge", block_source="edge")
        return
    for name, client in zip(names, clients):
        print(name)
        print(*timing_details(name, client, server), sep="\n")
        jump_and_queue_summary(client, server)
        tracker_cadence(client, server)
        measure(client, server)
        measure(client, server, one_tick_late=True)
    if args.windows == "tracker":
        # Settled pre-action anchors. The nominal offset follows matching C03
        # streams. Keep intentional combat and unrelated repositioning in the
        # full receipt analysis, outside these continuous free replay windows.
        windows = tuple((alt + 559, alt + 26, alt, count)
                        for alt, count in ((530, 68), (666, 475), (4015, 480)))
        measure_free(server, clients, windows)
        movement_sprint_probe(clients[1], 666, 475)


if __name__ == "__main__":
    main()
