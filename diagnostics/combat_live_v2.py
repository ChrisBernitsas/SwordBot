"""Compare controlled native input, the v2 budget and wire-seeded local movement."""

import argparse
from bisect import bisect_left
from collections import Counter, defaultdict, deque
import json
from math import dist
from pathlib import Path

from diagnostics.analyze_click_burst import attack_down, index_ticks, load
from learning.combat_space import ClickBudget, CombatSpec
from physics.attack import step_attack_input
from physics.knockback import decode_velocity_packet
from physics.movement import ClientMovement, FlatGround, MovementInput, step_movement
from physics.targeting import MouseOver, PickKind

SECOND = 1_000_000_000


def rolling_peak(times):
    queue = deque()
    peak = 0
    for now in times:
        while queue and now - queue[0] >= SECOND:
            queue.popleft()
        queue.append(now)
        peak = max(peak, len(queue))
    return peak


def click_trials(rows, trials, attacks, *, dispatch=step_attack_input):
    ticks = index_ticks(rows)
    for trial in trials:
        action = trial.get("action")
        if action in (None, "jump-probe") or "end_ms" not in trial:
            continue
        start, stop = trial["start_ms"], trial["end_ms"]
        window = [e for e in rows if start <= e["ms"] <= stop]
        downs = [e for e in window if attack_down(e)]
        tick_counts = Counter(e["tick"] for e in downs)
        actual_wires = [e for e in window if e["type"] in ("attack", "swing_send")]
        group = Counter(e["type"] for e in actual_wires)
        expected = Counter()
        mismatches = []
        press_times = []
        projected = ClickBudget(CombatSpec())
        suppressed = 0
        if tick_counts:
            counter = 0
            lo, hi = min(tick_counts), max(tick_counts)
            for i in range(lo, hi + 1):
                tick = ticks[i]
                if not tick.end:
                    continue
                cache = (tick.start.get("aim") or {}).get("cached") or {}
                kind = PickKind[cache.get("kind", "MISS")]
                tick_it = dispatch(counter, MouseOver(kind, target_id=cache.get("id")),
                                            queued_presses=tick_counts[i], held=tick.end["keys"]["attack"],
                                            using_item=tick.start["blocking"])
                counter = tick_it.miss_counter
                expected.update(swing_send=tick_it.swing_calls, attack=len(tick_it.attempts))
                actual = Counter(e["type"] for e in tick.wire)
                if (actual["swing_send"], actual["attack"]) != (tick_it.swing_calls, len(tick_it.attempts)):
                    mismatches.append(dict(tick=i, queued=tick_counts[i], prior_kind=kind.name,
                                           expected=[tick_it.swing_calls, len(tick_it.attempts)],
                                           actual=[actual["swing_send"], actual["attack"]]))
                stamp = tick.start["elapsed_ns"]
                remaining, _ = projected.at(stamp)
                offered = tick_counts[i]
                allowed = min(remaining, offered, 3)
                projected.spend(stamp, allowed)
                suppressed += offered - allowed
                press_times.extend([stamp] * offered)
        device = [e.get("device_event_ns") for e in downs]
        yield dict(trial=trial["trial"], action=action, completed=trial.get("captured", True), pick=trial["pick"],
                   ticks=dict(tick_counts), queued=len(downs), actual_wire=dict(group), expected_wire=dict(expected),
                   tick_mismatches=mismatches, outcomes=[attacks.get(e["seq"]) for e in actual_wires if e["type"] == "attack"],
                   native_posts=len(trial.get("posted_ns", ())), native_budget_waits=trial.get("budget_waits"),
                   native_rolling=rolling_peak(trial.get("posted_ns", ())),
                   device_rolling=rolling_peak(device) if all(t is not None for t in device) else None,
                   input_poll_rolling=rolling_peak([e["elapsed_ns"] for e in downs]),
                   tick_start_rolling=rolling_peak(press_times), projected_rejected=suppressed)


def landing_reset(start, finish, cooldown, *, travel=step_movement):
    """Use the recorded START state and resulting key bits for one free movement step."""
    pose = start["jump_state"]
    controls = finish["keys"]
    move = ClientMovement(tuple(pose["position"]), tuple(pose["motion"]), pose["ground"],
                          jump_ticks=cooldown, sprint_ticks=600 if finish["me"]["sprinting"] else 0)
    keys = MovementInput(forward=controls["w"], back=controls["s"], left=controls["a"], right=controls["d"],
                         jump=controls["jump"], sprint=finish["me"]["sprinting"])
    # Earlier frames have no lateral collisions in these marked stationary controls.
    predicted = travel(move, keys, FlatGround(4), yaw=finish["me"]["yaw"],
                              using_item=finish["me"]["blocking"])
    matched_axis = dist(predicted.position, finish["me"]["pos"])
    matched_motion = dist(predicted.velocity, finish["motion"])
    return predicted, matched_axis, matched_motion


def jump_trials(rows, config, trials, server, *, travel=step_movement):
    ticks = index_ticks(rows)
    starts = [t.start for t in ticks.values() if t.end and "jump_state" in t.start]
    starts_seq = [e["seq"] for e in starts]
    for trial in trials:
        if trial.get("action") != "jump-probe" or "end_ms" not in trial:
            continue
        cursor, stop = trial["start_ms"], trial["end_ms"]
        window = [e for e in rows if cursor <= e["ms"] <= stop]
        jumping = [e for e in window if e["type"] == "input" and e["binding"] == "jump" and e["down"]]
        velocity = [e for e in window if e["type"] == "velocity" and e["id"] == config["attacker"]]
        results = []
        for wire in velocity:
            incoming = decode_velocity_packet(tuple(wire["raw"]))
            nearby = starts[bisect_left(starts_seq, wire["seq"]):][:3]
            applied = next((s for s in nearby if dist(s["jump_state"]["motion"], incoming) < 1e-9), None)
            source = [e for e in server if e["type"] == "velocity_send" and
                      e["player"] == e["target"] == wire["id"] and e["raw"] == wire["raw"] and
                      -2 <= wire["ms"] - e["ms"] <= 250]
            item = dict(receipt=wire["seq"], vector=incoming, server_candidates=[e["seq"] for e in source],
                        first_start=nearby[0]["tick"] if nearby else None)
            if applied:
                tick = ticks[applied["tick"]]
                before = applied["jump_state"]
                end = tick.end
                # Recover cooldown from the last native jump-down in this rested trial.
                downs = [row for row in jumping if row["tick"] <= applied["tick"]]
                prior_jump = False
                cooldown = 0
                for row in window:
                    if row["type"] != "tick" or row["tick"] >= applied["tick"]:
                        continue
                    predicted_start = ticks.get(row["tick"])
                    pressed = row["keys"]["jump"]
                    start_ground = (predicted_start.start.get("jump_state", {}).get("ground", False)
                                    if predicted_start else False)
                    cooldown = max(0, cooldown - 1) if pressed else 0
                    if pressed and start_ground and cooldown == 0:
                        cooldown = 10
                        prior_jump = True
                predicted, position_error, velocity_error = landing_reset(applied, end, cooldown, travel=travel)
                item.update(apply_tick=applied["tick"], receipt_to_start_ms=(applied["elapsed_ns"]-wire["elapsed_ns"]) / 1e6,
                            jump_down_tick=downs[-1]["tick"] if downs else None,
                            jump_down_minus_receipt_ms=((jumping[0]["elapsed_ns"]-wire["elapsed_ns"]) / 1e6
                                                        if jumping else None),
                            prior_jump=prior_jump, ground=before["ground"], held_start=before["held"],
                            held_motion=end["keys"]["jump"], predicted_jump=predicted.jump_ticks == 10,
                            local_dy=end["me"]["pos"][1]-before["position"][1],
                            local_dxyz=[b-a for a,b in zip(before["position"], end["me"]["pos"])],
                            local_motion=end["motion"], position_error=position_error, velocity_error=velocity_error)
            results.append(item)
        yield dict(trial=trial["trial"], nominal_jump_delay=trial["gap_ms"], acknowledged=trial.get("captured"),
                   down_ticks=[e["tick"] for e in jumping], velocity=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    args = parser.parse_args()
    folder = args.capture
    oneclient, _, attacks, _ = load(folder)
    with (folder / "server.jsonl").open() as stream:
        server = list(map(json.loads, stream))
    with (folder / "stimulus.jsonl").open() as stream:
        config, *records = map(json.loads, stream)
    trials = defaultdict(dict)
    for record in records:
        trials[record["trial"]].update(record)
    clicks = list(click_trials(oneclient, trials.values(), attacks))
    jumps = list(jump_trials(oneclient, config, trials.values(), server))
    print(json.dumps(dict(clicks=clicks, jumps=jumps), indent=2))


if __name__ == "__main__":
    main()
