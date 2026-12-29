"""Correlate managed localhost rounds with client input and server damage."""

import argparse
from bisect import bisect_left, bisect_right
from collections import Counter
import json
from math import dist, hypot
from pathlib import Path
from statistics import mean

from physics.damage import attack_damage
from physics.validate_duel import read_trace, weapon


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
                yield current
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


def client_summary(rows, human, target):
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
    w_taps, jump_near_kb, release = 0, 0, None
    for previous, current in zip(ticks, ticks[1:]):
        keys, old = current["keys"], previous["keys"]
        if old["w"] and not keys["w"]:
            release = current
        if release and not old["w"] and keys["w"] and current["tick"] - release["tick"] <= 3:
            i = bisect_left(shot_times, release["ms"] - 100)
            w_taps += i < len(shot_times) and shot_times[i] <= release["ms"] + 100
        if previous["me"]["ground"] and not current["me"]["ground"] and keys["jump"] and current["motion"][1] > 0:
            i = bisect_right(velocity, current["ms"])
            jump_near_kb += i > 0 and current["ms"] - velocity[i - 1] <= 150
    return dict(physical_edges=len(taps) if human else None, cached_kinds=picks if human else None,
                cached_target_edges=len(selected) if human else None, mean_cached_pick_range=mean(pick_ranges) if pick_ranges else None, swings=len(swing), packets=len(shots),
                ticks=len(ticks), kit_mismatch=sum((r["armor"], r["item"]) != (20, 276) for r in ticks),
                sprint_ticks=sum(r["me"]["sprinting"] for r in ticks), actions=actions,
                lateral_ticks=sum(a or d for a, d in lateral),
                lateral_changes=sum(a != b and any(a) and any(b) for a, b in zip(lateral, lateral[1:])),
                w_tap_candidates=w_taps, jump_reset_candidates=jump_near_kb), shots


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


def analyze(folder):
    server = read_trace(folder / "server.jsonl", 1, "shutdown")
    clients = {side: read_trace(folder / f"{name}.jsonl", 2, "round_session_stop")
               for side, name in (("human", "lunar"), ("bot", "oneclient"))}
    spans = windows(server)
    client_spans = {side: windows(rows, nested=True) for side, rows in clients.items()}
    for key, boundaries in spans.items():
        end = boundaries["round_end"]
        # A cancelled countdown emits an end marker without a scored start.
        if "round_start" not in boundaries and end.get("result") == "aborted" and end["duration_ms"] == 0:
            continue
        start = boundaries["round_start"]
        rows = server[start["seq"] + 1:end["seq"]]
        entities = {side: start[f"{side}_entity"] for side in clients}
        roles = {eid: side for side, eid in entities.items()}
        client_metrics, shots = {}, {}
        for side, capture in clients.items():
            boundary = client_spans[side][key]
            low, high = (boundary[k] for k in ("round_start", "round_end"))
            for marker, authoritative in ((low, start), (high, end)):
                if any(marker["round"][k] != authoritative[k] for k in ("server_tick", "distance", "opponent")):
                    raise ValueError(f"mismatched client marker for {key}")
            if capture[0]["me"] != entities[side]:
                raise ValueError(f"unexpected client identity for {key}")
            client_metrics[side], shots[side] = client_summary(
                capture[low["seq"] + 1:high["seq"]], side == "human", entities["bot" if side == "human" else "human"])
        compact = []
        for begin, before, after, wires in attacks(rows):
            actor, target = begin["player"], begin["target"]
            source, victim = state(before or begin, actor), state(before or begin, target)
            kind = classify(before, after)
            raw = before["incoming"] if before else None
            base = attack_damage(weapon(source["item"]))
            critical = raw == 1.5 * base and source["fall"] > 0 and not source["ground"]
            dx, dy, dz = [b - a for a, b in zip(source["pos"], victim["pos"])]
            v = [x / 8000 for x in wires[0]["raw"]] if len(wires) == 1 else None
            compact.append(dict(seq=begin["seq"], ms=begin["ms"], tick=begin["tick"], actor=roles[actor],
                                target=roles[target], kind=kind, damage_seq=before["seq"] if before else None,
                                critical_signature=critical, incoming=raw, sprint=source["sprinting"],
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
            client_metrics[side]["paired"] = sum(r["client_seq"] is not None for r in handlers)
        accepted = [r for r in compact if r["kind"] in ("fresh", "override")]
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
        yield dict(round=key[1], opponent=start["opponent"], distance=start["distance"], result=end["result"],
                   duration_ms=end["duration_ms"], hp=[end.get("human_health"), end.get("bot_health")],
                   first_hit=dict(actor=first["actor"], delay_ms=first["ms"] - start["ms"],
                                  critical_signature=first["critical_signature"]) if first else None,
                   spacing_mean=mean(spacing) if spacing else None,
                   spacing_bands=[sum(x < 2 for x in spacing), sum(2 <= x <= 3.4 for x in spacing),
                                  sum(x > 3.4 for x in spacing)],
                   server_kit_mismatch={side: sum((state(r, eid)["armor"], state(r, eid)["item"]) != (20, 276)
                                                  for r in frames.values()) for side, eid in entities.items()},
                   clients=client_metrics, attacks=compact, combos={gap: combos(accepted, gap) for gap in (12, 15, 20)})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    args = parser.parse_args()
    for round_result in analyze(args.capture):
        print(json.dumps(round_result))


if __name__ == "__main__":
    main()
