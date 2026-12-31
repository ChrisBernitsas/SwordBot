"""Correlate managed localhost rounds with client input and server damage."""

import argparse
from bisect import bisect_left, bisect_right
from collections import Counter
import json
from math import atan2, degrees, dist, hypot
from pathlib import Path
from statistics import mean

from learning.combat_space import CURRENT_FIELDS
from physics.damage import Weapon, attack_damage, mitigate_melee_damage
from physics.validate_duel import Metrics, inspect_attacks, read_trace

CRITICAL_DAMAGE = {attack_damage(w, critical=True) for w in Weapon}
POLICY_METRICS = {name: CURRENT_FIELDS.index(name) for name in (
    "horizontal_range_div4", "own_pitch_div90", "aim_pitch_error_div90",
    "own_ground", "ground_jump_if_pressed", "local_rtt_known")}


def state(row, entity):
    return next(x for x in row["states"] if x["id"] == entity)


def classify(before, after):
    if before is None or after is None:
        return "unresolved_damage" if before or after else "no_damage_call"
    if not after["accepted"]:
        return "rejected"
    target = state(before, before["player"])
    return ("override" if target["resistance"] > target["max_resistance"] / 2
            and before["incoming"] > target["last_damage"] else "fresh")


def attacks(rows):
    current = None
    for row in rows:
        kind = row["type"]
        if kind == "attack_begin":
            if current is not None:
                raise ValueError("nested attack handler")
            current = [row, None, None, []]
        elif current is not None:
            begin, _, _, wire = current
            if kind in ("damage_begin", "damage_end") and (row["attacker"], row["player"]) == (begin["player"], begin["target"]):
                index = 1 if kind == "damage_begin" else 2
                if current[index] is not None:
                    raise ValueError("multiple damage calls within one attack")
                current[index] = row
            elif kind == "velocity_send" and row["target"] == row["player"] == begin["target"]:
                wire.append(row)
            elif kind == "attack_end" and row["player"] == begin["player"] and row["target"] == begin["target"]:
                yield (*current, row)
                current = None
    if current is not None:
        raise ValueError("incomplete attack handler")


def combos(events, gap):
    runs = []
    for hit in events:
        if not runs or hit["tick"] - runs[-1]["last"] > gap or hit["actor"] != runs[-1]["actor"]:
            if runs:
                prior = runs[-1]
                prior["end"] = "gap" if hit["tick"] - prior["last"] > gap else "counter_hit"
            runs.append(dict(actor=hit["actor"], first=hit["tick"], last=hit["tick"], hits=1, end="round_end"))
        else:
            runs[-1]["last"] = hit["tick"]
            runs[-1]["hits"] += 1
    return runs


def windows(rows, nested=False):
    spans = {}
    for row in rows:
        if row["type"] in ("round_start", "round_end"):
            payload = row["round"] if nested else row
            key = (payload["session_id"], payload["round_id"])
            stage = spans.setdefault(key, {})
            if row["type"] in stage:
                raise ValueError(f"duplicate round boundary: {key}")
            stage[row["type"]] = row
    return spans


def movement_details(ticks, rows, target):
    samples = []
    for row in ticks:
        own = row["me"]
        foe = next((other for other in row["others"] if other["id"] == target), None)
        if foe is None:
            continue
        x, _, z = (b - a for a, b in zip(own["pos"], foe["pos"]))
        gap = hypot(x, z)
        err = abs((degrees(atan2(-x, z)) - own["yaw"] + 180) % 360 - 180)
        samples.append((row, gap, err))

    counts = Counter()
    for (prior, _, _), (row, gap, error) in zip(samples, samples[1:]):
        if row["tick"] != prior["tick"] + 1:
            continue
        own, keys = row["me"], row["keys"]
        counts["visible"] += 1
        counts["far"] += gap >= 5
        counts["far_forward"] += gap >= 5 and keys["w"]
        counts["far_facing"] += gap >= 5 and error <= 45
        counts["far_up"] += gap >= 5 and own["pitch"] <= -15
        counts["blocking"] += own["blocking"]
        counts["far_blocking"] += gap >= 5 and own["blocking"]
        counts["back"] += keys["s"]
        jump = prior["me"]["ground"] and not own["ground"] and keys["jump"] and row["motion"][1] > 0
        counts["jump_candidates"] += jump
        counts["far_sprint_jump_candidates"] += jump and gap >= 5 and own["sprinting"] and error <= 45
    choice_counts = Counter()
    for row in rows:
        if row["type"] == "policy_decision" and row.get("policy") in ("v2a", "v2b"):
            _, _, _, _, jump, sprint, attack, sneak, use = row["choices"]
            features = {name: row["features"][index] for name, index in POLICY_METRICS.items()}
            gap = 4 * features["horizontal_range_div4"]
            up = gap >= 5 and features["own_pitch_div90"] <= -15 / 90
            choice_counts.update(dict(decisions=1, attack=attack, far_attack=attack if gap >= 3.6 else 0,
                                      burst=attack > 1, jump=jump, sprint=sprint, sneak=sneak,
                                      grounded_jump=jump and features["own_ground"] > 0,
                                      eligible_jump=jump and features["ground_jump_if_pressed"] > 0,
                                      use=use != 0, far_use=gap >= 5 and use != 0,
                                      far_up=up, far_up_with_downward_error=up and features["aim_pitch_error_div90"] > 10 / 90,
                                      local_rtt_known=features["local_rtt_known"] > 0))
    return dict(samples=counts, policy=choice_counts)


def client_summary(rows, human, target, expected_kit=(20, 276)):
    ticks = [r for r in rows if r["type"] == "tick"]
    shots = [r for r in rows if r["type"] == "attack" and r["target"] == target]
    taps = [r for r in rows if r["type"] == "input" and r["binding"] == "attack" and r["down"]]
    picks = Counter((r.get("aim", {}).get("cached") or {}).get("kind", "unavailable") for r in taps)
    selected = [r["aim"] for r in taps if (r.get("aim", {}).get("cached") or {}).get("id") == target]
    pick_ranges = [dist(aim["eye"], aim["cached"]["point"]) for aim in selected if "point" in aim["cached"]]
    lateral = [(r["keys"]["a"], r["keys"]["d"]) for r in ticks]
    swing = [r for r in rows if r["type"] == "swing_send"]
    actions = Counter(r["action"] for r in rows if r["type"] == "action")
    velocity = [r["ms"] for r in rows if r["type"] == "velocity" and r["id"] == target_of_client(ticks)]
    shot_times = [r["ms"] for r in shots]
    w_taps, receipt_to_jump_ms, release = 0, [], None
    for previous, current in zip(ticks, ticks[1:]):
        keys, old = current["keys"], previous["keys"]
        if old["w"] and not keys["w"]:
            release = current
        if release and not old["w"] and keys["w"] and current["tick"] - release["tick"] <= 3:
            i = bisect_left(shot_times, release["ms"] - 100)
            w_taps += i < len(shot_times) and shot_times[i] <= release["ms"] + 100
        if previous["me"]["ground"] and not current["me"]["ground"] and keys["jump"] and current["motion"][1] > 0:
            i = bisect_right(velocity, current["ms"])
            if i > 0 and current["ms"] - velocity[i - 1] <= 150:
                receipt_to_jump_ms.append(current["ms"] - velocity[i - 1])
    return dict(physical_edges=len(taps) if human else None, cached_kinds=picks if human else None,
                cached_target_edges=len(selected) if human else None, mean_cached_pick_range=mean(pick_ranges) if pick_ranges else None, swings=len(swing), packets=len(shots),
                ticks=len(ticks), kit_mismatch=sum((r["armor"], r["item"]) != expected_kit for r in ticks),
                sprint_ticks=sum(r["me"]["sprinting"] for r in ticks), actions=actions,
                lateral_ticks=sum(a or d for a, d in lateral),
                lateral_changes=sum(a != b and any(a) and any(b) for a, b in zip(lateral, lateral[1:])),
                w_tap_candidates=w_taps, jump_reset_candidates=len(receipt_to_jump_ms), receipt_to_jump_ms=receipt_to_jump_ms, **movement_details(ticks, rows, target)), shots


def target_of_client(ticks):
    return ticks[0]["me"]["id"] if ticks else None


def match_sends(handlers, sends):
    """Pair only where every viable FIFO alignment agrees, allowing one extra send."""
    drops = [None] if len(handlers) == len(sends) else (
        range(len(sends)) if len(sends) == len(handlers) + 1 else ())
    alignments = []
    for drop in drops:
        proposed = [r for i, r in enumerate(sends) if i != drop]
        if all(-2 <= handler["ms"] - send["ms"] <= 250 for handler, send in zip(handlers, proposed)):
            alignments.append(proposed)
    if not alignments:
        return
    for handler, *candidates in zip(handlers, *alignments):
        packet = candidates[0]
        if all(p["seq"] == packet["seq"] for p in candidates):
            handler["client_seq"] = packet["seq"]
            handler["send_to_handle_ms"] = handler["ms"] - packet["ms"]


def capture_index(paths, *, allow_incomplete=False):
    index = {}
    for path in paths:
        # A disconnect or manual stop is valid if both boundaries are present.
        if allow_incomplete:
            capture = read_trace(path, 2, None, allow_incomplete=True)
        else:
            with path.open("rb") as stream:
                stream.seek(max(path.stat().st_size - 4096, 0))
                reason = json.loads(stream.readlines()[-1])["reason"]
            if reason not in ("round_session_stop", "manual", "player_or_connection_changed"):
                raise ValueError(f"{path}: unexpected recorder stop {reason}")
            capture = read_trace(path, 2, reason)
        for key, boundaries in windows(capture, nested=True).items():
            if key in index:
                raise ValueError(f"duplicate client segment for {key}")
            index[key] = capture, boundaries
    return index


def analyze(folder, *, client_paths=None, server_path=None, mechanics=None, allow_incomplete=False):
    server = read_trace(server_path or folder / "server.jsonl", 1, "shutdown")
    if client_paths is None:
        client_paths = {"human": [folder / "lunar.jsonl"], "bot": [folder / "oneclient.jsonl"]}
    clients = {side: capture_index(paths, allow_incomplete=allow_incomplete) for side, paths in client_paths.items()}
    for key, boundaries in windows(server).items():
        end = boundaries.get("round_end")
        if end is None or "round_start" not in boundaries:
            continue
        start = boundaries["round_start"]
        rows = server[start["seq"] + 1:end["seq"]]
        if mechanics is not None:
            inspect_attacks(rows, mechanics)
        entities = {side: start[f"{side}_entity"] for side in clients}
        roles = {eid: side for side, eid in entities.items()}
        kits = {side: (start.get("kits", {}).get(side, {}).get("armor_points", 20),
                       start.get("kits", {}).get(side, {}).get("weapon_id", 276)) for side in clients}
        client_metrics, shots, connections = {}, {}, {}
        for side, index in clients.items():
            capture, markers = index.get(key, (None, {}))
            low, high = (markers.get(k) for k in ("round_start", "round_end"))
            if low is None or high is None:
                client_metrics[side], shots[side] = None, []
                continue
            for marker, authoritative in ((low, start), (high, end)):
                if any(marker["round"][k] != authoritative[k] for k in ("server_tick", "distance", "opponent")):
                    raise ValueError(f"mismatched client marker for {key}")
            if capture[0]["me"] != entities[side]:
                raise ValueError(f"unexpected client identity for {key}")
            connections[side] = capture[0]["server"]
            client_metrics[side], shots[side] = client_summary(
                capture[low["seq"] + 1:high["seq"]], side == "human",
                entities["bot" if side == "human" else "human"], kits[side])
        compact = []
        for begin, before, after, wires, attack_end in attacks(rows):
            actor, target = begin["player"], begin["target"]
            if actor not in roles or target not in roles:
                continue
            source, victim = state(before or begin, actor), state(before or begin, target)
            kind = classify(before, after)
            raw = before["incoming"] if before else None
            critical = raw in CRITICAL_DAMAGE and source["fall"] > 0 and not source["ground"]
            amount = raw - victim["last_damage"] if kind == "override" else raw
            prevented = (mitigate_melee_damage(amount, blocking=False, armor_points=victim["armor"])
                         - mitigate_melee_damage(amount, blocking=True, armor_points=victim["armor"])
                         if kind in ("fresh", "override") and victim["blocking"] else 0.)
            sprint_cleared = (after is not None and kind in ("fresh", "override")
                              and source["sprinting"]
                              and not state(attack_end, actor)["sprinting"])
            dx, dy, dz = [b - a for a, b in zip(source["pos"], victim["pos"])]
            v = [x / 8000 for x in wires[0]["raw"]] if len(wires) == 1 else None
            compact.append(dict(seq=begin["seq"], ms=begin["ms"], tick=begin["tick"], actor=roles[actor],
                                target=roles[target], kind=kind, damage_seq=before["seq"] if before else None,
                                critical_signature=critical, incoming=raw, sprint=source["sprinting"],
                                sprint_cleared=sprint_cleared, blocking=victim["blocking"], prevented=prevented,
                                source_item=source["item"],
                                source_ground=source["ground"], target_ground=victim["ground"],
                                target_motion=victim["motion"], separation=hypot(dx, dz),
                                hp_delta=victim["health"] - state(after, target)["health"] if after else None,
                                wire_seq=wires[0]["seq"] if v is not None else None, wire=v,
                                wire_raw=wires[0]["raw"] if v is not None else None,
                                target_resistance=victim["resistance"],
                                wire_horizontal=hypot(v[0], v[2]) if v is not None else None,
                                direction=[dx, dz], client_seq=None, displacement={}))
        for side in clients:
            handlers = [r for r in compact if r["actor"] == side]
            match_sends(handlers, shots[side])
            if client_metrics[side] is None:
                continue
            client_metrics[side]["paired"] = sum(r["client_seq"] is not None for r in handlers)
        accepted = [r for r in compact if r["kind"] in ("fresh", "override")]
        for side, entity in entities.items():
            block_starts = [r for r in rows if r["type"] == "use_end" and r["player"] == entity
                            and state(r, entity)["blocking"]]
            releases = [r for r in rows if r["type"] == "release_end" and r["player"] == entity]
            recent_toggle = [r for r in rows if r["type"] == "action_end" and r["player"] == entity
                             and r["action"] == "START_SPRINTING"]
            markers = [(list((r["ms"], r["seq"]) for r in events), label)
                       for events, label in ((block_starts, "block_start"), (releases, "use_release"),
                                             (recent_toggle, "sprint_restart"))]
            for hit in (h for h in accepted if h["actor"] == side):
                for stamps, label in markers:
                    index = bisect_left(stamps, (hit["ms"], hit["seq"]))
                    after = stamps[index][0] - hit["ms"] if index < len(stamps) else None
                    before = hit["ms"] - stamps[index - 1][0] if index else None
                    hit[f"{label}_after_ms"] = after
                    hit[f"{label}_before_ms"] = before
        frames = {r["tick"]: r for r in rows if r["type"] == "tick_end"}
        spacing = [hypot(*(a - b for a, b in zip(state(r, entities["human"])["pos"][::2],
                                                 state(r, entities["bot"])["pos"][::2]))) for r in frames.values()]
        for hit in accepted:
            if hit["wire"] is None:
                continue
            entity = entities[hit["target"]]
            origin = state(server[hit["wire_seq"]], entity)["pos"]
            followup = next((n for n in accepted if n["seq"] > hit["seq"] and n["target"] == hit["target"]), None)
            dx, dz = hit["direction"]
            distance = hypot(dx, dz)
            vx, _, vz = hit["wire"]
            hit["wire_away"] = (vx * dx + vz * dz) / distance if distance else None
            hit["wire_transverse"] = (-vx * dz + vz * dx) / distance if distance else None
            for offset in (1, 3, 5):
                frame = frames.get(hit["tick"] + offset)
                if frame is None or (followup and followup["seq"] < frame["seq"]) or state(frame, entity)["health"] <= 0:
                    continue
                x, y, z = [b - a for a, b in zip(origin, state(frame, entity)["pos"])]
                hit["displacement"][offset] = dict(horizontal=hypot(x, z), y=y,
                    away=(x * dx + z * dz) / distance if distance else None,
                    transverse=(-x * dz + z * dx) / distance if distance else None)
        first = accepted[0] if accepted else None
        yield dict(session=key[0], connections=connections, round=key[1], opponent=start["opponent"], distance=start["distance"], result=end["result"],
                   duration_ms=end["duration_ms"], hp=[end.get("human_health"), end.get("bot_health")],
                   first_hit=dict(actor=first["actor"], delay_ms=first["ms"] - start["ms"],
                                  critical_signature=first["critical_signature"]) if first else None,
                   spacing_mean=mean(spacing) if spacing else None,
                   spacing_bands=[sum(x < 2 for x in spacing), sum(2 <= x <= 3.4 for x in spacing),
                                  sum(x > 3.4 for x in spacing)],
                   server_kit_mismatch={side: sum((state(r, eid)["armor"], state(r, eid)["item"]) != kits[side]
                                                  for r in frames.values()) for side, eid in entities.items()},
                   clients=client_metrics, attacks=compact, combos={gap: combos(accepted, gap) for gap in (12, 15, 20)})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--server", type=Path)
    parser.add_argument("--mechanics", type=Path, help="write the separate observed-state mechanics comparison")
    parser.add_argument("--lunar", type=Path, action="append")
    parser.add_argument("--oneclient", type=Path, action="append")
    parser.add_argument("--allow-incomplete-clients", action="store_true",
                        help="validate client prefixes and leave rounds without both client markers unpaired")
    args = parser.parse_args()
    paths = None if args.lunar is None and args.oneclient is None else {
        "human": args.lunar or [], "bot": args.oneclient or []}
    mechanics = Metrics() if args.mechanics else None
    for round_result in analyze(args.capture, client_paths=paths, server_path=args.server, mechanics=mechanics,
                                allow_incomplete=args.allow_incomplete_clients):
        print(json.dumps(round_result))
    if mechanics is not None:
        args.mechanics.write_text("\n".join(mechanics.report()) + "\n")


if __name__ == "__main__":
    main()
