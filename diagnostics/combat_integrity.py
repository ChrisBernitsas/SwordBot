"""Audit recorded blocking acceleration and match suspect movement to loopback handlers."""

from argparse import ArgumentParser
from bisect import bisect_left
from collections import Counter, defaultdict, deque
from itertools import product
import json
from math import dist, hypot
from pathlib import Path

from physics.movement import ClientMovement, FlatGround, MovementInput, step_movement
from physics.native_combat_replay import Probes
from physics.validate_duel import iter_trace

TOLERANCE = .0005  # Older tick-end positions have five decimal places.
FAST = .22         # Typical settled vanilla sprint is about .28 blocks/tick.


def movement_fits(start, end, controls, attacks, using, probes):
    initial = start["jump_state"]
    x, y, z = initial["position"]
    vx, vy, vz = initial["motion"]
    jump = initial["ground"] and .4 < end["pos"][1]-y < .43
    world = FlatGround(4.)
    fits = []
    # Prior air movement factor and pre-travel attack damping are not directly
    # sampled. Keep both candidates where available, and report residual fit.
    for air, damping in product((False,True), (.6,1.) if attacks and start["own_sprint"] else (1.,)):
        state = ClientMovement((x,y,z),(vx*damping,vy,vz*damping),initial["ground"],
                               jump_ticks=0 if jump else 10,
                               sprint_ticks=start["own_sprint_timer"] if damping == 1. else 0,
                               sprint_flag=start["own_sprint"] and damping == 1.,
                               sprint_speed=start["own_move_speed"] > .11 and damping == 1.,
                               air_sprinting=air)
        if state.position[1] < world.height:
            continue
        options = dict(yaw=end["yaw"],using_item=using)
        modeled = step_movement(state,controls,world,**options)
        native = probes.travel(state,controls,world,**options) if probes is not None else modeled
        target = end["pos"]
        fits.append((hypot(modeled.position[0]-target[0],modeled.position[2]-target[2]),
                     max(dist(modeled.position,native.position),dist(modeled.velocity,native.velocity)),
                     damping, air))
    return fits


def predict(start, end, controls, attacks, using, probes):
    return min(movement_fits(start, end, controls, attacks, using, probes), default=(None, None))[:2]


def bounds_distance(aim, target):
    box = next((p["box"] for p in aim.get("players",()) if p["id"]==target),None)
    if box is None:
        return None
    eye = aim["eye"]
    nearest = [min(max(x,a-.10000000149),b+.10000000149) for x,a,b in zip(eye,*box,strict=True)]
    return dist(eye,nearest)


def managed_events(path):
    # A disconnect can close a recorder cleanly before the round-stop marker arrives.
    return iter_trace(path, 2, ("round_session_stop", "player_or_connection_changed"))


OUTBOUND = {"use_send", "release_send", "action", "move_send", "attack", "swing_send"}


def align_outbound(events):
    """Associate late Netty writes only when their C03 position identifies the tick."""
    tick, tail = None, []
    for event in events:
        if tick is not None and event["type"] in (
            "tick_start", "tick", "policy_decision", "round_start", "round_end", "round_stop", "end",
        ):
            yield tick
            yield from tail
            tick, tail = None, []
        if event["type"] == "tick":
            tick = event
        elif tick is None:
            yield event
        else:
            tail.append(event)
            reported = event.get("reported_pos")
            if event["type"] == "move_send" and reported is not None and dist(reported, tick["me"]["pos"]) < .00001:
                yield from (row for row in tail if row["type"] in OUTBOUND)
                yield tick
                yield from (row for row in tail if row["type"] not in OUTBOUND)
                tick, tail = None, []
    if tick is not None:
        yield tick
        yield from tail


def scan_client(path, prefix, probes, *, inputs=False):
    events = lambda: managed_events(path)
    decisions = {e["tick"]:e for e in events() if e["type"]=="policy_decision"}
    counters, samples, pending = Counter(), [], []
    round_data, start, velocity = None, None, None
    requests, swings = deque(), deque()
    for event in align_outbound(events()):
        kind = event["type"]
        if kind=="start":
            own = event["me"]
        elif kind=="round_start":
            requests.clear()
            swings.clear()
            round_data = event["round"]
            if not round_data["opponent"].startswith(prefix):
                round_data = None
            else:
                counters["rounds"] += 1
                velocity = None
        elif kind in ("round_end","round_stop"):
            round_data = None
        elif kind=="tick_start":
            start, pending = event, []
        elif kind=="velocity" and event["id"]==own:
            velocity = event
            pending.append(event)
        elif kind in ("use_send","release_send","action","move_send","attack","swing_send"):
            pending.append(event)
        elif inputs and kind in ("track_entity_flags","own_speed_receive") and event["id"] == own:
            pending.append(event)
        if round_data and (kind=="swing_send" or kind=="policy_decision" and event["choices"][6]):
            requested = kind=="policy_decision"
            window, count = (requests,event["choices"][6]) if requested else (swings,1)
            now = event["decision_elapsed_ns"] if requested else event["elapsed_ns"]
            while window and now-window[0]>=1_000_000_000:
                window.popleft()
            window.extend([now]*count)
            prefix_key = "request" if requested else "wire_swing"
            counters[prefix_key+"_over_round_cap"] += len(window)>round_data["bot_cps"]
        if kind!="tick" or not round_data or start is None or start["tick"]!=event["tick"]:
            continue
        decision = decisions.get(event["tick"])
        if decision is None:
            counters["round_ticks_without_policy"] += 1
            continue
        counters["decisions"] += 1
        keys, me = event["keys"], event["me"]
        initial = start["jump_state"]
        dx,dy,dz = (p-q for p,q in zip(me["pos"],initial["position"],strict=True))
        horizontal = hypot(dx,dz)
        attacks = [e for e in pending if e["type"]=="attack"]
        moves = [e for e in pending if e["type"]=="move_send" and "reported_pos" in e]
        buttons = decision["choices"]
        counters["requested_presses"] += buttons[6]
        counters["actual_swings"] += sum(e["type"]=="swing_send" for e in pending)
        counters["attack_packets"] += len(attacks)
        valid_target = round_data["human_entity"]
        for attack in attacks:
            counters["wrong_target_packets"] += attack["target"]!=valid_target
            lower = bounds_distance(start.get("aim",{}),attack["target"])
            if lower is not None:
                counters["reach_evaluable"] += 1
                counters["necessary_distance_gt_three"] += lower>3.000001
            if start["blocking"]:
                counters["attack_from_blocked_start"] += 1
                counters["unreleased_attack_at_blocked_start"] += not any(
                    e["type"]=="release_send" and e["seq"]<attack["seq"] for e in pending)
        counters["blocking_ticks"] += me["blocking"]
        counters["blocking_and_sprinting"] += me["blocking"] and me["sprinting"]
        if not inputs and not me["blocking"]:
            continue
        controls = MovementInput(*(keys[name] for name in ("w","s","a","d","jump","sprint","sneak")))
        fits = movement_fits(start,me,controls,attacks,me["blocking"],probes)
        block_error, parity = min(fits,default=(None,None))[:2]
        free_error, _ = predict(start,me,controls,attacks,False,None) if me["blocking"] else (None,None)
        if me["blocking"]:
            counters["blocking_model_mismatch"] += block_error is None or block_error>TOLERANCE
            counters["blocking_axis_test_limited"] += block_error is not None and free_error is not None and abs(block_error-free_error)<=TOLERANCE
        target = next((p for p in event["others"] if p["id"]==valid_target),None)
        toward = None
        if target:
            relx,_,relz = (a-b for a,b in zip(target["pos"],initial["position"],strict=True))
            length = hypot(relx,relz)
            toward = (dx*relx+dz*relz)/length if length else None
        samples.append(dict(file=path.name,round=round_data["round_id"],tick=event["tick"],seq=event["seq"],ms=event["ms"],
                            own=own, target=valid_target, speed=horizontal,toward=toward,start_ground=initial["ground"],
                            ground=me["ground"],start_block=start["blocking"],sprint=me["sprinting"],
                            before=initial["motion"],after=event["motion"],delta=[dx,dy,dz],keys=keys,request=buttons,
                            pos=moves[-1]["reported_pos"] if moves else None,block_error=block_error,
                            free_error=free_error,native_error=parity,wire=pending,
                            last_velocity=velocity,velocity_age_ms=event["ms"]-velocity["ms"] if velocity else None))
        if inputs:
            samples[-1].update(block=me["blocking"], sneak=me["sneaking"], start_sprint=start["own_sprint"],
                               start_sprint_timer=start["own_sprint_timer"], move_input=event.get("move_input"),
                               start_pos=initial["position"], end_pos=me["pos"], yaw=me["yaw"],
                               target_pos=target["pos"] if target else None,
                               damped_fit=min((f[0] for f in fits if f[2]==.6),default=None),
                               undamped_fit=min((f[0] for f in fits if f[2]==1.),default=None))
            if me["sneaking"]:
                no_sneak, _ = predict(start, me, MovementInput(controls.forward, controls.back, controls.left,
                    controls.right, controls.jump, controls.sprint), attacks, me["blocking"], None)
                samples[-1]["without_sneak_error"] = no_sneak
    return counters,samples


def server_evidence(server, samples):
    wanted = defaultdict(list)
    for sample in samples:
        if sample["pos"] is not None:
            wanted[sample["own"],tuple(sample["pos"])].append(sample)
    active = None
    for row in iter_trace(server,1,"shutdown"):
        kind = row["type"]
        if kind=="round_start":
            active = row["round_id"]
        elif kind=="round_end":
            active = None
        if active is None or kind!="move_end" or "reported_pos" not in row:
            continue
        for sample in wanted.get((row["player"],tuple(row["reported_pos"])),()):
            if active!=sample["round"] or abs(sample["ms"]-row["ms"])>500:
                continue
            own = next(p for p in row["states"] if p["id"]==sample["own"])
            if own["pos"] != row["reported_pos"]:
                continue
            if "server" in sample and abs(sample["server"]["ms"]-sample["ms"]) <= abs(row["ms"]-sample["ms"]):
                continue
            sample["server"] = dict(tick=row["tick"],seq=row["seq"],ms=row["ms"],block=own["blocking"],
                                    sprint=own["sprinting"], sneak=own["sneaking"], motion=own["motion"],pos=own["pos"])


def lunar_evidence(paths, samples):
    by_round = defaultdict(list)
    for path in paths:
        active = None
        for row in managed_events(path):
            if row["type"]=="round_start":
                active = row["round"]["round_id"]
            elif row["type"]=="round_end":
                active = None
            elif active is not None and row["type"]=="tick":
                by_round[active].append((row["ms"],row["seq"],row["others"]))
    for s in samples:
        rows = by_round[s["round"]]
        mid = bisect_left(rows,(s["ms"],))
        if not rows:
            continue
        ms,seq,others = min(rows[max(0,mid-1):mid+1],key=lambda r:abs(r[0]-s["ms"]))
        target = next((p for p in others if p["id"]==s["own"]),None)
        if target is not None and abs(ms-s["ms"])<=50:
            s["lunar"] = dict(seq=seq,ms=ms,block=target["blocking"],sneak=target["sneaking"],pos=target["pos"])


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("captures",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--library",type=Path)
    parser.add_argument("--policy",default="overnight-a-")
    parser.add_argument("--inputs", action="store_true", help="include all aligned policy ticks and sneak controls")
    args = parser.parse_args()
    probes = Probes(args.library) if args.library else None
    totals, rows = Counter(), []
    for path in sorted(args.captures.glob("oneclient-*.jsonl")):
        count,samples = scan_client(path,args.policy,probes,inputs=args.inputs)
        totals.update(count)
        rows.extend(samples)
    if not rows:
        parser.error("no matching blocking samples")
    fast = [s for s in rows if s["speed"]>=FAST]
    scored = rows if args.inputs else fast
    server_evidence(args.captures/"server.jsonl",scored)
    lunar_evidence(sorted(args.captures.glob("lunar-*.jsonl")),scored)
    with args.output.open("x") as out:
        for row in rows:
            print(json.dumps(row),file=out)
    print(json.dumps(dict(totals,fast=len(fast),native_max=max(
        (r["native_error"] for r in rows if r["native_error"] is not None),default=None),
        fastest=sorted(fast,key=lambda s:-s["speed"])[:3]),indent=2))


if __name__ == "__main__":
    main()
