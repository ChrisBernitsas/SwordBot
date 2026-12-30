"""Compare bounded re-entry interventions from synchronized localhost capture cuts."""

import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import replace
import json
from multiprocessing import get_context
from pathlib import Path
from random import Random
from statistics import median

import torch

from diagnostics.combat_analysis import match_sends, state
from diagnostics.human_reentry import rounds
from learning import reentry_search as search
from learning.nextgen_rollout import DecisionClient, sample_actions
from learning.reentry_replay import setup, tracked_actions
from learning.reentry_specialist import CappedScript, PARAMETER_PRESETS, ReentrySpecialist
from physics.damage import Weapon
from physics.duel import AttackIntent, Duel, DuelConfig, TargetingYaw, VelocityUpdate
from physics.equipment import Armor, ArmorMaterial
from physics.scheduler import DuelScheduler, Packet, PlayerMovementPacket, WalkingReports, SwordUse, SprintAction
from physics.timing import MS_NS, TickClock
from physics.tracking import position_wire

FRESH_SEED = 1_496_789_000
ROLES = ("human","bot")
IRON_WOOD = Armor(ArmorMaterial.LEATHER, ArmorMaterial.LEATHER, ArmorMaterial.IRON, ArmorMaterial.IRON)


def collect_windows(path):
    with path.open() as stream:
        for row in map(json.loads,stream):
            if row["result"] == "aborted":
                continue
            by_seq = {h["seq"]:h for h in row["attacks"]}
            for phase in row["phases"]:
                if phase["evidence"] not in ("turn_and_run","backpedal") or phase["peak_gap"] < 5:
                    continue
                hits = [by_seq[seq] for seq in phase["hit_handlers"] if by_seq[seq]["kind"] in ACCEPTED]
                own = [h for h in hits if h["actor"]=="human"]
                inc = [h for h in hits if h["actor"]=="bot"]
                first_crit = bool(own and own[0]["critical_signature"])
                critical = any(h["critical_signature"] for h in own)
                before = [s for s in row["human"] if phase["exit_ms"]-300 <= s["ms"] <= phase["exit_ms"]
                          and s["command_inward"] is not None and s["command_inward"] < -.5]
                anchor = max(row["anchors"][0]["ms"]+120, (before[0]["ms"] if before else phase["exit_ms"])-65)
                yield dict(round=row["round"],episode=phase["number"],mode=row["opponent"],result=row["result"],
                           anchor_ms=anchor,exit_ms=phase["exit_ms"],peak_ms=phase["peak_ms"],end_ms=phase["end_ms"],
                           finish_ms=phase["end_contact_ms"],exit=phase["evidence"],
                           max_gap=phase["peak_gap"],reclosed=phase["reclosed"],
                           margin=phase["damage_margin"],critical=critical,first_critical=first_crit,incoming=len(inc),outgoing=len(own),
                           **measured_actions(row,phase,own),
                           handlers=hits)


def measured_actions(row, phase, attacks):
    samples=[r for r in row["human"] if phase["peak_ms"]-150 <= r["ms"] <= phase["end_contact_ms"]]
    launch=next((b for a,b in zip(samples,samples[1:]) if b["tick"]==a["tick"]+1 and
                 a["me"]["ground"] and not b["me"]["ground"] and b["me"]["sprinting"] and
                 b["keys"]["jump"] and b["motion"][1]>0 and (b["command_inward"] or 0)>.5),None)
    events=row["human_events"]
    first=attacks[0] if attacks else None
    sent=next((r for r in events if first and r["seq"]==first.get("client_seq") and r["type"]=="attack"),None)
    use=next((r for r in events if sent and r["seq"]>sent["seq"] and r["type"]=="use_send"
              and r["ms"]<phase["end_contact_ms"]),None)
    back=next((r for r in samples if sent and r["ms"]>=sent["ms"] and r["keys"]["s"]),None)
    release=next((b for a,b in zip(samples,samples[1:]) if sent and b["ms"]>=sent["ms"]
                  and a["keys"]["w"] and not b["keys"]["w"]),None)
    return dict(launch_gap=launch["gap"] if launch else None,
                launch_to_human_damage_ms=first["ms"]-launch["ms"] if first and launch else None,
                attack_to_use_ms=(use["elapsed_ns"]-sent["elapsed_ns"])/MS_NS if use else None,
                attack_to_back_ms=back["ms"]-sent["ms"] if back else None,
                attack_to_w_release_ms=release["ms"]-sent["ms"] if release else None)

ACCEPTED = ("fresh","override")


def monotonic_wall(rows):
    """Map one process's monotonic trace to the shared machine wall clock."""
    offset = round(median(r["ms"]*MS_NS-r["elapsed_ns"] for r in rows))
    return lambda r: r["elapsed_ns"]+offset


def tick_clock(times):
    times = sorted(times)
    if not times or times[0] < 0:
        raise ValueError("expected recorded boundaries after the cut")
    return TickClock(times[0],intervals_ns=tuple(max(1,b-a) for a,b in zip(times,times[1:])))


def pick_windows(rows, count):
    # Predeclare strata, then pick independently of policy or counterfactual score.
    groups = defaultdict(list)
    for r in rows:
        if not r["reclosed"]:
            continue
        if r["critical"] and r["incoming"] in (1,2):
            label = "critical-"+str(r["incoming"])
        elif not r["critical"] and r["margin"] < -1e-4:
            label = "lost-without-critical"
        else:
            continue
        groups[label].append(r)
    rng = Random(701569)
    chosen = []
    for name, group in groups.items():
        order = rng.sample(group,len(group))
        unique_rounds = {}
        for r in order:
            unique_rounds.setdefault(r["round"],r)
        chosen.extend(dict(r,stratum=name) for r in list(unique_rounds.values())[:count])
    return chosen


def cut_inputs(folder, chosen):
    desired = defaultdict(list)
    for case in chosen:
        desired[case["round"]].append(case)
    streams = [rounds(folder/(role+".jsonl")) for role in ("server","lunar","oneclient")]
    for server, *clients in zip(*streams,strict=True):
        start, sr, _ = server
        candidates = desired.get(start["round_id"],())
        if not candidates:
            continue
        if any(c[0]["round"]["round_id"] != start["round_id"] for c in clients):
            raise ValueError("round alignment mismatch")
        if any((v["armor_points"],v["weapon_id"]) != (11,268) for v in start["kits"].values()):
            continue
        server_at = monotonic_wall(sr)
        ids = [start[side+"_entity"] for side in ROLES]
        by_role = [c[1] for c in clients]
        client_at = [monotonic_wall(seq) for seq in by_role]
        prior_ticks = [[r for r in seq if r["type"]=="tick"] for seq in by_role]
        delays = [tuple(round(x*MS_NS) for x in start["latency_ms"][role]) for role in ROLES]
        server_ticks = [r for r in sr if r["type"]=="tick_end"]
        server_begin = [r for r in sr if r["type"]=="tick_begin"]
        for case in candidates:
            anchor = case["anchor_ms"]*MS_NS
            boundary = next((r for r in reversed(server_ticks) if server_at(r) <= anchor),None)
            if boundary is None:
                continue
            cut = server_at(boundary)
            offsets = [bisect_right([clock(r) for r in samples],cut)-1
                       for clock,samples in zip(client_at,prior_ticks,strict=True)]
            if min(offsets)<0:
                continue
            preceding = [samples[i] for samples,i in zip(prior_ticks,offsets,strict=True)]
            remote = [next((p for p in r["others"] if p["id"]==ids[1-i]),None)
                      for i,r in enumerate(preceding)]
            states = [state(boundary,entity) for entity in ids]
            if None in remote or min(s["health"] for s in states)<=0:
                continue
            recipes = []
            for p,(seq,clock,tick,i) in enumerate(zip(by_role,client_at,preceding,offsets,strict=True)):
                starts = [r for r in seq if r["type"]=="tick_start" and r["tick"]>tick["tick"] and clock(r)>=cut]
                before = [r for r in seq if clock(r)<=cut]
                moves = [r for r in before if r["type"]=="move_send"]
                sent_actions = [r for r in before if r["type"]=="action" and "SPRINTING" in r["action"]]
                # Keep the observed sample-to-packet phase. Future actions still generate their own packets.
                generation = defaultdict(list)
                at = None
                for r in seq:
                    if r["type"]=="tick_start":
                        at=clock(r)
                    elif at is not None and r["type"] in ("move_send","attack","use_send","release_send","action"):
                        dt = clock(r)-at
                        if 0 <= dt < 20*MS_NS:
                            generation[r["type"]].append(dt)
                queues = []
                matched = Counter()
                for send_type,handler_kind in (("attack","attack_begin"),("use_send","use_begin"),
                                               ("release_send","release_begin"),("action","action_begin")):
                    sends = [r for r in seq if r["type"]==send_type]
                    handles = [dict(r) for r in sr if r["type"]==handler_kind and r.get("player")==ids[p]]
                    match_sends(handles,sends)
                    lookup = {r["seq"]:r for r in sends}
                    for handler in handles:
                        send = lookup.get(handler.get("client_seq"))
                        if send is None:
                            continue
                        matched[send_type]+=1
                        if clock(send)<=cut<server_at(handler):
                            if send_type=="action" and send["action"]!=handler["action"]:
                                continue
                            queues.append((max(0,clock(send)+delays[p][0]-cut),send_type,send))
                # C03 lacks a unique ID. Carry only sends whose nominal arrival is after the cut.
                queues.extend((clock(r)+delays[p][0]-cut,"move_send",r)
                              for r in moves if clock(r)+delays[p][0]>cut)
                velocity_receipts=[r for r in seq if r["type"]=="velocity" and r["id"]==ids[p]]
                sent=[r for r in sr if r["type"]=="velocity_send" and r.get("target")==r.get("player")==ids[p]]
                inbound_lags=[]
                for r in sent:
                    when=server_at(r)
                    viable=[v for v in velocity_receipts if v["raw"]==r["raw"] and
                            -MS_NS <= clock(v)-when <= 250*MS_NS]
                    if len(viable)==1:
                        arrival=clock(viable[0])
                        inbound_lags.append(arrival-when)
                        if when<=cut<arrival:
                            queues.append((arrival-cut,"velocity",r))
                inbound=round(median(inbound_lags)) if inbound_lags else delays[p][1]
                seen = [(clock(r)-cut,r) for r in before if r["type"]=="policy_decision"][-32:]
                recorded = {r["tick"]:r["choices"] for r in seq if r["type"]=="policy_decision" and
                            cut < clock(r) <= case["finish_ms"]*MS_NS+200*MS_NS}
                rules = [r for r in before if r["type"] in ("track_relative","track_absolute") and r["id"]==ids[1-p]]
                wire = position_wire(tuple(remote[p]["pos"]))
                absolute = next((j for j in range(len(rules)-1,-1,-1)
                                 if rules[j]["type"]=="track_absolute"),None)
                if absolute is not None:
                    wire = tuple(rules[absolute]["position"])
                    for r in rules[absolute+1:]:
                        wire = tuple(a+b for a,b in zip(wire,r["delta"],strict=True))
                # Measured applied pose is authoritative for the client view; interpolation phase is approximate.
                recipes.append(dict(clock=tick_clock([clock(r)-cut for r in starts]),
                                    clock_ticks=[r["tick"] for r in starts],
                                    samples=prior_ticks[p][i:],events=[r for r in seq if r["type"]=="input"],
                                    generation={k:round(median(v)) for k,v in generation.items() if v},
                                    queues=sorted(queues,key=lambda r:(r[0],r[2]["seq"])),outbound=delays[p][0],
                                    inbound=max(0,inbound),matched=matched,last_move=moves,
                                    reported_sprint=sent_actions[-1]["action"]=="START_SPRINTING" if sent_actions else tick["me"]["sprinting"],
                                    wire=wire,recent_policy=seen, recorded=recorded))
            server_clock=tick_clock([server_at(r)-cut for r in server_begin if server_at(r)>cut])
            yield dict(case,cut=cut,recipes=recipes,server_clock=server_clock,local=preceding,
                       remote=remote,server=states,cap=start.get("bot_cps",30),
                       server_ticks=len(server_clock.intervals_ns)+1)


def restore(recipe, seed, ticks):
    players = []
    for local,server in zip(recipe["local"],recipe["server"],strict=True):
        source = setup(local,server)
        players.append(replace(source, weapon=Weapon.WOOD_SWORD, armor=IRON_WOOD,
                               damage=replace(source.damage,blocking=server["blocking"],hurt_time=server["hurt"])))
    duel = Duel(*players,seed=seed,config=DuelConfig(max_ticks=ticks,targeting_yaw=TargetingYaw.BODY))
    for p,(local,auth,r) in enumerate(zip(recipe["local"],recipe["server"],recipe["recipes"],strict=True)):
        m=local["me"]
        duel._clients[p]=replace(duel.clients[p],health=local["health"],blocking=m["blocking"],
                                 head_yaw=m["headYaw"],hurt_time=m["hurt"],reported_sprinting=r["reported_sprint"])
        duel._server[p]=replace(duel.server[p],feet=tuple(auth["pos"]),velocity=tuple(auth["motion"]),
                               yaw=auth["yaw"],pitch=auth["pitch"],on_ground=auth["ground"],
                               sprinting=auth["sprinting"],fall_distance=auth["fall"])
    generation_kinds={AttackIntent:"attack",PlayerMovementPacket:"move_send",SprintAction:"action"}
    def delay(packet,_):
        r=recipe["recipes"][packet.player]
        if not packet.to_server:
            return r["inbound"]
        key = ("use_send" if packet.payload.active else "release_send") if isinstance(
            packet.payload,SwordUse) else generation_kinds.get(type(packet.payload))
        return r["outbound"] + r["generation"].get(key,0)

    scheduler=DuelScheduler(duel,server_clock=recipe["server_clock"],
        client_clocks=tuple(r["clock"] for r in recipe["recipes"]),timing_seed=seed,
        delay_ns=delay,client_feedback=True)
    pending=[]
    for p,(remote,r) in enumerate(zip(recipe["remote"],recipe["recipes"],strict=True)):
        lane=scheduler._remotes[p]
        lane.wire=r["wire"]
        lane.view=replace(lane.view, feet=tuple(remote["pos"]),yaw=remote["yaw"],head_yaw=remote["headYaw"],
                          pitch=remote["pitch"],on_ground=remote["ground"],sprinting=remote["sprinting"],
                          hurt_time=remote["hurt"],blocking=remote["blocking"])
        lane._blocking=remote["blocking"]
        lane._target=lane.view.feet,lane.view.yaw,lane.view.pitch
        moves=r["last_move"]
        last_pos=next(((i,m) for i,m in reversed(list(enumerate(moves))) if "reported_pos" in m),None)
        look=next((m for m in reversed(moves) if "yaw" in m),None)
        if last_pos:
            i,m=last_pos
            old=scheduler._reporters[p]
            scheduler._reporters[p]=WalkingReports(tuple(m["reported_pos"]),
                (look["yaw"],look["pitch"]) if look else old.look,len(moves)-1-i)
        for due,kind,event in r["queues"]:
            if kind=="move_send":
                payload=PlayerMovementPacket(event["ground"],tuple(event["reported_pos"]) if "reported_pos" in event else None,
                                             (event["yaw"],event["pitch"]) if "yaw" in event else None)
            elif kind=="velocity":
                payload=VelocityUpdate(p,tuple(event["raw"]))
            elif kind=="attack":
                payload=AttackIntent(p,1-p)
            elif kind=="action":
                if event["action"] not in ("START_SPRINTING","STOP_SPRINTING"):
                    continue
                payload=SprintAction(event["action"]=="START_SPRINTING")
            else:
                payload=SwordUse(kind=="use_send")
            pending.append((due,event["seq"],Packet(p,kind!="velocity",payload)))
    # Reuse the normal transport queue for packets already sent at the cut.
    from heapq import heappush
    for due,_,p in sorted(pending,key=lambda x:x[:2]):
        heappush(scheduler._transit,(due,scheduler._sequence,p))
        lane=p.player,p.to_server
        scheduler._lane_due[lane]=max(due,scheduler._lane_due.get(lane,0))
        scheduler._sequence+=1
    return scheduler


def candidates():
    base = PARAMETER_PRESETS["ReentryPressure"]
    factors = dict(launch_gap=(5.8,7.35), launch_wait=(1,3), block_order=("block_first","no_block"),
                   release_w_ticks=(1,3), back_delay=(2,4), turn_delay=(-3,4), run_gap=(7.3,10.0))
    result = {"pressure":base, "selective":PARAMETER_PRESETS["ReentrySelective"]}
    for name,values in factors.items():
        for value in values:
            result[f"{name}={value}"]=replace(base,**{name:value})
    rng=Random(71190)
    for i in range(6):
        result[f"joint-{i+1}"]=replace(base,**{name:rng.choice((getattr(base,name),*values))
                                               for name,values in factors.items()})
    return result


def warm_bot(bot, recent, cap):
    from learning.combat_space import (CombatInput, CURRENT_FIELDS, HIST_INDICES, PITCH_COUNTS,
                                       RIGHT_BUTTON, YAW_COUNTS)

    modern = bot.modern = CombatInput(replace(bot.actor.spec,clicks_per_second=cap))
    active=[]
    for stamp,row in recent:
        if row["reset"]:
            active.clear()
        active.append((stamp,row))
    for stamp,r in active:
        yaw,pitch,fore,side,jump,sprint,attack,sneak,right=r["choices"]
        pitch_old=r["features"][CURRENT_FIELDS.index("own_pitch_div90")]*90
        pitch_new=max(-90.,min(90.,pitch_old+PITCH_COUNTS[pitch]*.15))
        modern.history.appendleft((stamp,tuple(r["features"][i] for i in HIST_INDICES)+(
            YAW_COUNTS[yaw]/1200,(pitch_new-pitch_old)/90,(0,1,-1)[fore],(0,1,-1)[side],
            jump,sprint,attack,sneak,RIGHT_BUTTON[right].presses,int(RIGHT_BUTTON[right].held))))
        if stamp > -1_000*MS_NS:
            modern.budget._times.extend([stamp]*attack)
    while len(modern.budget._times)>cap:
        modern.budget._times.popleft()


def measured_timing(recipe):
    return dict(server_ticks_observed=recipe["server_ticks"],
                clock_phase_ms=[r["clock"].phase_ns/MS_NS for r in recipe["recipes"]],
                server_phase_ms=recipe["server_clock"].phase_ns/MS_NS,
                client_intervals_ms=[median(r["clock"].intervals_ns)/MS_NS if r["clock"].intervals_ns else None
                                     for r in recipe["recipes"]],
                inbound_ms=[r["inbound"]/MS_NS for r in recipe["recipes"]],
                outbound_ms=[r["outbound"]/MS_NS for r in recipe["recipes"]],
                known_handler_pairs=[dict(r["matched"]) for r in recipe["recipes"]],
                retained_packets=[dict(Counter(k for _,k,_ in r["queues"])) for r in recipe["recipes"]])


def recorded_controls(r):
    play = tracked_actions(r["samples"],r["events"],0,False,attack_cap=3)
    indices={s["tick"]:i for i,s in enumerate(r["samples"])}
    def action(tick, obs):
        raw_tick=r["clock_ticks"][tick] if tick<len(r["clock_ticks"]) else -1
        return play(indices.get(raw_tick,len(r["samples"]))-1,obs)
    return action


@torch.no_grad()
def simulate(recipe, label, p):
    seed=1_521_000+recipe["round"]*100+recipe["episode"]
    recorded = p is None
    ticks=600 if not recorded else max(2,min(recipe["server_ticks"],
                                       (recipe["finish_ms"]*MS_NS-recipe["cut"])//(50*MS_NS)+3))
    scheduler=restore(recipe,seed,ticks)
    model="A162" if recipe["mode"].startswith("v2a") else "B162"
    actor=search.ACTORS[model]
    bot=DecisionClient(actor,seed)
    warm_bot(bot,recipe["recipes"][1]["recent_policy"],recipe["cap"])
    sampled=recipe["mode"].endswith("sampled")
    human=recorded_controls(recipe["recipes"][0]) if recorded else None
    script=None if recorded else CappedScript(ReentrySpecialist(seed,p),30)
    # Condition all forks on the same observed exit family, with optional delayed turn-away.
    # Branch and timing are experimental interventions, not inferred online labels.
    initial="run" if recipe["exit"]=="turn_and_run" else "back"
    delay=max(0,2+(p.turn_delay if p is not None else 0))
    started=False
    damage=[0.,0.]
    first_slice=[0,0]
    crit_slice=[0,0]
    slice_margin=0.
    first_contact=None
    fallback=0

    def act(player,tick,obs):
        nonlocal started,fallback
        if not player:
            if recorded:
                return human(tick,obs)
            if not started and tick>=delay:
                script.controller.enter(initial)
                started=True
            script.encode(obs,scheduler.feedback(0))
            return script.act(obs)
        obs_row=bot.encode(obs,scheduler.feedback(player))
        if recorded:
            r=recipe["recipes"][1]
            raw_tick=r["clock_ticks"][tick] if tick<len(r["clock_ticks"]) else -1
            raw_choices=r["recorded"].get(raw_tick)
            if raw_choices is not None:
                legal=bot.modern.pending[-1]
                attack=min(raw_choices[6],sum(legal)-1)
                return bot.action(obs,(*raw_choices[:6],attack,*raw_choices[7:]))
            fallback+=1
        choices,_=sample_actions(actor,torch.tensor([obs_row]),[bot],sampled)
        return bot.action(obs,tuple(choices[0].tolist()))

    while scheduler.duel.outcome is None:
        frame=scheduler.step_observed(act)
        when=(recipe["cut"]+frame.time_ns)/MS_NS
        if first_contact is None:
            a,b=[s.feet for s in scheduler.duel.server]
            if (a[0]-b[0])**2+(a[2]-b[2])**2<=3.4**2 and when>=recipe["peak_ms"]:
                first_contact=when
        for hit in frame.server.attacks:
            if hit.damage.accepted:
                who=hit.intent.attacker
                damage[who]+=hit.damage.applied_damage
                if recipe["end_ms"]-50<=when<recipe["finish_ms"]:
                    first_slice[who]+=1
                    crit_slice[who]+=hit.damage.critical_eligible
                    slice_margin+=(1 if who==0 else -1)*hit.damage.applied_damage
    outcome=scheduler.duel.outcome
    return dict(arm=label,round=recipe["round"],episode=recipe["episode"],rival=model,
                sampled=sampled,stratum=recipe["stratum"],win=outcome.winner==0,
                timeouts=outcome.winner is None, ticks=frame.server.tick,
                damage=damage,contact_hits=first_slice,contact_crits=crit_slice,contact_margin=slice_margin,
                first_contact_ms=first_contact,stats=dict(damage_dealt=damage[0],damage_taken=damage[1]),
                cut_ms=recipe["cut"]/MS_NS,end_type=outcome.reason.value,recorded_fallback=fallback)


def run_forks(recipe):
    recorded=simulate(recipe,"recorded-input",None)
    return (dict(round=recipe["round"],episode=recipe["episode"],stratum=recipe["stratum"],
                 observed_hits=[recipe["outgoing"],recipe["incoming"]],
                 observed_critical=recipe["critical"],observed_margin=recipe["margin"],
                 recorded_control=recorded,timing=measured_timing(recipe)),
            [simulate(recipe,name,p) for name,p in candidates().items()])


def main():
    from dataclasses import asdict

    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("captures",type=Path,help="local archived run with excursions.jsonl and raw traces")
    p.add_argument("source",type=Path,help="local directory of frozen A162/B162 checkpoints")
    p.add_argument("output",type=Path)
    p.add_argument("--per-stratum",type=int,default=4)
    p.add_argument("--fresh-pairs",type=int,default=12)
    p.add_argument("--workers",type=int,default=4)
    args=p.parse_args()
    if min(args.per_stratum,args.fresh_pairs,args.workers)<1:
        p.error("positive bounds required")
    args.output.mkdir()
    cases=list(collect_windows(args.captures/"excursions.jsonl"))
    (args.output/"recorded-exchanges.jsonl").write_text("".join(json.dumps(r)+"\n" for r in cases))
    chosen=pick_windows(cases,args.per_stratum)
    recipes=list(cut_inputs(args.captures/"raw",chosen))
    if not recipes:
        raise ValueError("no reconstructable pre-re-entry cuts")
    print(f"{len(cases)} archived exchanges, {len(recipes)}/{len(chosen)} selected cuts restored",flush=True)
    params=candidates()
    (args.output/"config.json").write_text(json.dumps(dict(candidates={k:asdict(v) for k,v in params.items()},
        chosen=[[r["round"],r["episode"]] for r in chosen],fresh_seed=FRESH_SEED),indent=2)+"\n")
    all_rows=defaultdict(list)
    with get_context("spawn").Pool(args.workers,search.initialize,(args.source,)) as pool, (
        args.output/"restored.jsonl").open("x",buffering=1) as out:
        for control,variants in pool.imap(run_forks,recipes):
            print(json.dumps(dict(control=control,variants=variants)),file=out)
            for r in variants:
                all_rows[r["arm"]].append(r)
        ranked={name:search.score(rows) for name,rows in all_rows.items()}
        selected=sorted(params,key=lambda name:(ranked[name]["score"],ranked[name]["damage_margin"]),reverse=True)[:2]
        print(json.dumps(dict(selected=selected,restored=ranked)),flush=True)
        frontier={k:params[k] for k in dict.fromkeys((*selected,"pressure","selective"))}
        tasks=[(key,p,rival,FRESH_SEED,args.fresh_pairs,sampled)
               for key,p in frontier.items() for rival in (*search.LEARNED,"Max","Fixed","P4")
               for sampled in ((True,False) if rival in search.LEARNED else (True,))]
        results=[]
        with (args.output/"fresh.jsonl").open("x",buffering=1) as test:
            for row in pool.imap(search.evaluate,tasks):
                print(json.dumps(row),file=test)
                results.append(dict(arm=row["arm"],rival=row["rival"],sampled=row["sampled"],**search.score(row["bouts"])))
    (args.output/"summary.json").write_text(json.dumps(dict(selected=selected,restored=ranked,fresh=results),indent=2)+"\n")


if __name__=="__main__":
    main()
