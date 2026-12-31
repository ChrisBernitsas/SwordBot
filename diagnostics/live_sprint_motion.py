"""Audit client attack slowdown using complete portions of managed captures."""

import argparse
from bisect import bisect_left, bisect_right
from collections import Counter
from dataclasses import replace
import json
from math import hypot
from pathlib import Path

from diagnostics.combat_analysis import capture_index
from physics.movement import ClientMovement, FlatGround, MovementInput, step_movement

NS_MS = 1_000_000


def horizontal_error(a, b):
    return hypot(a[0]-b[0],a[2]-b[2])


def movement_case(start,end,prior,section):
    pre = start["jump_state"]
    keys = end["keys"]
    # Infer integration from the actual recorded keys, yaw, use and sprint.
    # Jump/collision and packet application inside this tick can confound a fit.
    if (keys["jump"] or any(r["type"]=="velocity" for r in section)
            or pre["position"][1]<4 or end["me"]["pos"][1]<4
            or start["blocking"] or end["me"]["blocking"]
            or not prior["me"]["sprinting"]):
        return None
    x, y, z = pre["motion"]
    if hypot(x,z)<.06:
        return None
    controls = MovementInput(keys["w"],keys["s"],keys["a"],keys["d"],False,
                             keys["sprint"],keys["sneak"])
    state = ClientMovement(tuple(pre["position"]),tuple(pre["motion"]),pre["ground"],
                           sprint_ticks=1,air_sprinting=True)
    slowed = replace(state,velocity=(.6*x,y,.6*z),sprint_ticks=0)
    settings = dict(yaw=end["me"]["yaw"], sprint_override=end["me"]["sprinting"])
    fits = [step_movement(s,controls,FlatGround(4.),**settings) for s in (state,slowed)]
    scores = [max(horizontal_error(m.position,end["me"]["pos"]),horizontal_error(m.velocity,end["motion"]))
              for m in fits]
    return dict(error_plain=scores[0],error_slowed=scores[1],
                input_speed=hypot(x,z), output_speed=hypot(end["motion"][0],end["motion"][2]),
                displacement=horizontal_error(pre["position"],end["me"]["pos"]),
                prediction_reduction=horizontal_error(fits[0].position,fits[1].position),
                supports_slowed=scores[1]<.005 and scores[0]-scores[1]>.02,
                supports_plain=scores[0]<.005 and scores[1]-scores[0]>.02)


def audit(rows, side, capture, bounds):
    lo, hi = [bounds.get(k) for k in ("round_start","round_end")]
    if lo is None or hi is None:
        return
    clip = capture[lo["seq"]+1:hi["seq"]]
    own = capture[0]["me"]
    wires = [r for r in clip if r["type"]=="velocity" and r["id"]==own]
    wire_ids = [r["seq"] for r in wires]
    attacks = [r for r in clip if r["type"]=="attack"]
    attack_ids = [r["seq"] for r in attacks]
    handlers = {h["client_seq"]:h for h in rows["attacks"]
                if h["actor"]==side and h["client_seq"] is not None}
    starts = {r["tick"]:r for r in clip if r["type"]=="tick_start"}
    start_rows = list(starts.values())
    start_ids = [r["seq"] for r in start_rows]
    end_rows = [r for r in clip if r["type"]=="tick"]
    end_by_tick = {r["tick"]:r for r in end_rows}
    count = Counter(receipts=len(wires),attacks=len(attacks),paired=len(handlers))
    for wire in wires:
        j = bisect_right(start_ids,wire["seq"])
        if j==len(start_rows):
            continue
        start = start_rows[j]
        end = end_by_tick.get(start["tick"])
        if end is None or max(abs(x-y) for x,y in zip(wire["v"],start["jump_state"]["motion"],strict=True))>1e-6:
            continue
        count["attributed_first_applied"] += 1
        index = bisect_left(attack_ids,start["seq"])
        if index<len(attacks) and attacks[index]["seq"] < end["seq"]:
            count["attack_on_first_applied_tick"] += 1
        elif start["jump_state"]["ground"] and end["keys"]["jump"] and not end["me"]["ground"]:
            count["candidate_jump_on_first_applied_tick"] += 1
    evidence = []
    for attack in attacks:
        idx = bisect_left(start_ids,attack["seq"])-1
        j = bisect_left(wire_ids,attack["seq"])
        signed_before = (attack["elapsed_ns"]-wires[j-1]["elapsed_ns"])/NS_MS if j else None
        signed_after = (wires[j]["elapsed_ns"]-attack["elapsed_ns"])/NS_MS if j<len(wires) else None
        hit = handlers.get(attack["seq"])
        if signed_before is not None and signed_before<=50:
            count["attack_within_50ms_after_receipt"] += 1
        if signed_after is not None and signed_after<=50:
            count["attack_within_50ms_before_receipt"] += 1
        if idx<0:
            continue
        start = start_rows[idx]
        end = end_by_tick.get(start["tick"])
        prior = end_by_tick.get(start["tick"]-1)
        if end is None or prior is None or end["seq"]<=attack["seq"] or attack_ids[bisect_left(attack_ids,start["seq"])]!=attack["seq"]:
            continue
        section = capture[start["seq"]+1:end["seq"]]
        if any(r["type"]=="move_send" and r["seq"]<attack["seq"] for r in section):
            continue
        result = movement_case(start,end,prior,section)
        if result is None:
            continue
        recent_wire = wires[j-1] if j else None
        assigned = bool(recent_wire and recent_wire["seq"] < start["seq"]
                        and (start["elapsed_ns"]-recent_wire["elapsed_ns"])/NS_MS<=85
                        and max(abs(x-y) for x,y in zip(recent_wire["v"],start["jump_state"]["motion"],strict=True))<=1e-6)
        evidence.append(dict(result,round=rows["round"],side=side,seq=attack["seq"],tick=start["tick"],
                             outcome=hit["kind"] if hit else "unpaired",
                             defender_resistance=hit["target_resistance"] if hit else None,
                             server_attacker_sprinting=hit["sprint"] if hit else None,
                             attributed_wire=assigned,wire_seq=recent_wire["seq"] if assigned else None,
                             after_receipt_ms=signed_before,before_receipt_ms=signed_after))
    return dict(round=rows["round"],side=side,opponent=rows["opponent"],counts=count,evidence=evidence)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder",type=Path)
    a = p.parse_args()
    clients = {side:capture_index([a.folder/"raw"/f"{name}.jsonl"],allow_incomplete=True)
               for side,name in (("human","lunar"),("bot","oneclient"))}
    for row in map(json.loads,(a.folder/"rounds.jsonl").open()):
        for side,index in clients.items():
            entry = index.get((row["session"],row["round"]))
            result = audit(row,side,*entry) if entry else None
            if result is not None:
                print(json.dumps(result))


if __name__ == "__main__":
    main()
