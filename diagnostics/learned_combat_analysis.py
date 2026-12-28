"""Audit managed learned-policy decisions and short disengagements from recorded inputs."""

import argparse
from collections import Counter
import json
from math import cos, dist, hypot, radians, sin
from pathlib import Path
from statistics import median

from diagnostics.combat_analysis import windows
from diagnostics.deploy_lab import OUT
from diagnostics.trained_policy import Model, Reference, reference_observation
from learning.curriculum_env import bearing, controls
from physics.geometry import Bounds
from physics.targeting import ClientTarget, ClientView, pick_player
from physics.validate_duel import read_trace


def stance(choices):
    _, _, forward, strafe, jump, sprint, _ = choices
    return dict(w=forward == 1, s=forward == 2, a=strafe == 2, d=strafe == 1,
                jump=bool(jump), sprint=bool(sprint))


def toward(raw, yaw, choices):
    dx, _, dz, distance, _, _ = bearing(reference_observation(raw))
    if distance == 0:
        return 0.
    keys = stance(choices)
    angle = radians(yaw)
    fore = int(keys["w"]) - int(keys["s"])
    side = int(keys["a"]) - int(keys["d"])
    return ((side * cos(angle) - fore * sin(angle)) * dx +
            (fore * cos(angle) + side * sin(angle)) * dz) / distance


def groups(rows):
    current = None
    for row in rows:
        if row["type"] == "policy_decision":
            current = [row]
        elif current is not None:
            current.append(row)
            if row["type"] == "tick":
                yield current
                current = None


def episodes(samples):
    """After contact, flag contiguous excursions from 4 back to 3.4 blocks."""
    engaged = False
    start = None
    for i, sample in enumerate(samples):
        distance = sample["distance"]
        if start is not None and distance <= 3.4:
            yield samples[start:i], True
            start = None
        if distance <= 3.4:
            engaged = True
        if engaged and start is None and distance >= 4:
            start = i
    if start is not None:
        yield samples[start:], False


def server_pursuit(path):
    """Split actual closure into each player's signed horizontal displacement."""
    round_id, human, bot, current, previous = None, None, None, [], None
    with path.open() as stream:
        for row in map(json.loads, stream):
            event = row["type"]
            if event == "round_start":
                round_id, human, bot = row["round_id"], row["human_entity"], row["bot_entity"]
                current, previous = [], None
            elif event == "round_end":
                assert round_id == row["round_id"]
                retreats = []
                for part, reclosed in episodes(current):
                    if len(part) < 10:
                        continue
                    # Include the threshold-crossing frame in the five-tick closure sample.
                    last = part[-1]["index"]
                    tail = current[max(0, last - 3):last + 2] if reclosed else part[-5:]
                    retreats.append(dict(ticks=len(part), peak=max(p["distance"] for p in part),
                                         reclosed=reclosed,
                                         human_final_inward=median(p["human"] for p in tail),
                                         bot_final_inward=median(p["bot"] for p in tail)))
                away = [p for p in current if p["distance"] >= 6 and p["human"] <= -.05]
                yield round_id, dict(excursions=retreats, far_human_away=len(away),
                                     far_human_away_bot_closing=sum(p["bot"] > .05 for p in away),
                                     far_human_away_gap_closing=sum(p["bot"] + p["human"] > .02 for p in away))
                round_id = None
            elif event == "tick_end" and round_id is not None:
                positions = {x["id"]: x["pos"] for x in row["states"]}
                h, b = positions[human], positions[bot]
                distance = hypot(h[0] - b[0], h[2] - b[2])
                hi = bi = 0.
                if previous is not None:
                    ph, pb = previous
                    dx, dz = ph[0] - pb[0], ph[2] - pb[2]
                    gap = hypot(dx, dz)
                    if gap:
                        hi = ((ph[0] - h[0]) * dx + (ph[2] - h[2]) * dz) / gap
                        bi = ((b[0] - pb[0]) * dx + (b[2] - pb[2]) * dz) / gap
                current.append(dict(distance=distance, human=hi, bot=bi, index=len(current)))
                previous = h, b


def audit(folder):
    import torch

    torch.set_num_threads(1)
    rows = read_trace(folder / "oneclient.jsonl", 2, "round_session_stop")
    server = dict(server_pursuit(folder / "server.jsonl"))
    refs = {v: Reference(Model.load(OUT / f"harder-{v}/best.pt")) for v in ("v3", "v4")}
    for (_, round_id), boundaries in windows(rows, nested=True).items():
        start, stop = (boundaries[event] for event in ("round_start", "round_end"))
        target = start["round"]["human_entity"]
        model = start["round"]["opponent"]
        ref = refs[model[:2]]
        stats = Counter()
        max_error = 0.
        max_rotation = [0., 0.]
        samples = []
        previous_end = None
        for events in groups(rows[start["seq"] + 1:stop["seq"]]):
            decision, end = events[0], events[-1]
            aim = next(row["aim"] for row in events if row["type"] == "tick_start" and row["tick"] == decision["tick"])
            raw, choices = decision["input"], decision["choices"]
            obs = reference_observation(raw)
            if decision["reset"]:
                ref.reset()
            predicted, _, picked = ref.tick(raw, decision.get("draws"))
            max_error = max(max_error, max(abs(a - b) for a, b in zip(predicted, decision["features"], strict=True)))
            stats["choice_mismatch"] += picked != choices
            # Rebuild each next model input from the executed history even if this choice disagreed.
            ref.features.last_action = tuple(choices)
            action = controls(obs, picked)
            if decision["tick"] != end["tick"]:
                raise ValueError("Decision and tick-end did not pair")
            stats["key_mismatch"] += any(end["keys"][name] != value for name, value in stance(picked).items())
            for i, (actual, expected) in enumerate(zip((aim["yaw"], aim["pitch"]), (action.yaw, action.pitch))):
                max_rotation[i] = max(max_rotation[i], abs(actual - expected))
                stats[("yaw_mismatch", "pitch_mismatch")[i]] += abs(actual - expected) > (2e-4 if i == 0 else 2e-5)
            stats["sprint_true"] += end["me"]["sprinting"]
            stats["grounded_jumps"] += bool(raw[10] and choices[4] == 1)
            stats["jumps_observed"] += bool(raw[10] and choices[4] and not end["me"]["ground"] and end["motion"][1] > 0)
            stats["jumps_without_press"] += bool(raw[10] and not choices[4] and not end["me"]["ground"] and end["motion"][1] > 0)
            stats["client_pose_mismatch"] += dist(aim["eye"], (raw[0], raw[1] + 1.62, raw[2])) > 1e-5
            target_view = next((p for p in aim["players"] if p["id"] == target), None)
            if target_view is not None:
                low, high = target_view["box"]
                feet = ((low[0] + high[0]) / 2, low[1], (low[2] + high[2]) / 2)
                stats["target_pose_mismatch"] += dist(feet, raw[12:15]) > 1e-5
                stats["target_pose_checked"] += 1
            cached = (aim.get("cached") or {}).get("id") == target
            wire = sum(row["type"] == "attack" and row["target"] == target for row in events)
            swings = sum(row["type"] == "swing_send" for row in events)
            box = ClientTarget(target, Bounds(*target_view["box"]), target_view["pickable"]) if target_view else None
            view = ClientView(tuple(raw[:3]), action.yaw, action.pitch)
            feasible = pick_player(view, box, floor_height=4).target_id == target
            _, _, _, distance, yaw_error, _ = bearing(obs)
            inward = 0. if distance == 0 else (
                (end["me"]["pos"][0] - raw[0]) * (raw[12] - raw[0]) +
                (end["me"]["pos"][2] - raw[2]) * (raw[14] - raw[2])) / distance
            taps = action.attack_presses
            stats.update(decisions=1, forward=choices[2] == 1, back=choices[2] == 2, left=choices[3] == 2,
                         right=choices[3] == 1, jump=choices[4] == 1, sprint=choices[5] == 1,
                         taps=taps, swings=swings, wire=wire, cached=cached and taps,
                         ray=feasible and taps, wire_ray=wire * feasible, wire_cached=wire * cached,
                         swing_mismatch=swings != taps, taps_above_3_6=taps and distance > 3.6)
            far = distance >= 6
            level = abs(raw[13] - raw[1]) < .2
            upward = aim["pitch"] <= -15 and level
            for key, flag in (("far", far), ("near", distance <= 3.4)):
                if flag:
                    stats.update({key: 1, f"{key}_forward": choices[2] == 1, f"{key}_level": level,
                                  f"{key}_inward": inward > .02, f"{key}_aimed": abs(yaw_error) <= 45,
                                  f"{key}_up": upward, f"{key}_tap": taps, f"{key}_ray": feasible and taps})
            if upward and far:
                stats["far_up_turn"] += action.pitch < raw[7] - .01
            if previous_end is not None and decision["tick"] == previous_end["tick"] + 1:
                stats["preceding_tick_checked"] += 1
                stats["preceding_pos_changed"] += dist(previous_end["me"]["pos"], raw[:3]) > 1e-5
                prior_target = next((p for p in previous_end["others"] if p["id"] == target), None)
                if prior_target is not None:
                    stats["prior_target_yaw_checked"] += 1
                    stats["prior_target_yaw_changed"] += abs(prior_target["yaw"] - raw[15]) > 2e-4
            previous_end = end
            samples.append(dict(tick=end["tick"], ms=decision["ms"], distance=distance,
                                inward=inward, command_inward=toward(raw, action.yaw, picked) > .2,
                                forward=choices[2] == 1))
        excursions = []
        for part, reclosed in episodes(samples):
            if len(part) < 10:
                continue
            excursions.append(dict(start_ms=part[0]["ms"], last_ms=part[-1]["ms"], ticks=len(part),
                                   peak=max(s["distance"] for s in part), reclosed=reclosed,
                                   median_inward=median(s["inward"] for s in part),
                                   command_inward=sum(s["command_inward"] for s in part) / len(part),
                                   forward=sum(s["forward"] for s in part) / len(part)))
        first_contact = next((s["ms"] - start["ms"] for s in samples if s["distance"] <= 3.4), None)
        yield dict(round=round_id, model=model, distance=start["round"]["distance"], stats=stats,
                   max_feature_error=max_error, max_rotation_error=max_rotation,
                   first_contact_ms=first_contact, excursions=excursions, server_pursuit=server[round_id])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    for result in audit(parser.parse_args().capture):
        print(json.dumps(result))
