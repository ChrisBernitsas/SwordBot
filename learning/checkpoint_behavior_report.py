"""Summarize recorded decisions, client states and combat handlers without rerunning bouts."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from statistics import median

MS = 1_000_000


def read(path):
    with path.open() as stream:
        yield from map(json.loads, stream)


def median_or_none(xs):
    return median(xs) if xs else None


def decision_metrics(rows):
    keys = Counter()
    lengths = defaultdict(list)
    transitions, reversals, previous, since = Counter(), Counter(), None, {}
    for row in rows:
        if previous is not None and row["ns"]-previous["ns"]>75*MS:
            previous = None
            since.clear()
        for k, held in row["keys"].items():
            keys[k] += held
            if previous is not None and previous["keys"][k] != held:
                transitions[k] += 1
            if held and k not in since:
                since[k] = row["ns"]
            if not held and k in since:
                lengths[k].append((row["ns"]-since.pop(k))/MS)
        if previous is not None:
            for axis in ("yaw","pitch"):
                before, after = previous[axis], row[axis]
                reversals[axis] += (before*after<0 and min(abs(before),abs(after))>=5
                                    and row["ns"]-previous["ns"]<=75*MS)
        previous = row
    return dict(decisions=len(rows), held=dict(keys), transitions=dict(transitions), reversals=dict(reversals),
                closed_holds_ms=dict(lengths), taps=sum(r["taps"] for r in rows),
                abs_yaw=[abs(r["yaw"]) for r in rows], abs_pitch=[abs(r["pitch"]) for r in rows],
                up=sum(r["pitch_after"]<=-15 for r in rows),
                grounded_jump=sum(r["ground"] and r["keys"]["jump"] for r in rows))


def combat(row):
    hits = Counter()
    candidates = Counter()
    pending, restart = None, None
    complete_pairs = Counter()
    d = row["decisions"]
    edges = []
    open_taps, taps = {}, []
    for previous, now in zip(d,d[1:]):
        a,b = previous["keys"],now["keys"]
        changes = (("W-release", a["w"] and not b["w"]),("S-press", not a["s"] and b["s"]),
                   ("sneak", not a["sneak"] and b["sneak"]),("block-use", not a["use"] and b["use"]),
                   ("sprint-binding", a["sprint"]!=b["sprint"]))
        edges.extend((now["ns"],key) for key, changed in changes if changed)
        for key, starting in (("w",False),("s",True)):
            if now["ns"]-previous["ns"]>75*MS:
                open_taps.pop(key,None)
            if a[key] == b[key]:
                continue
            if b[key] == starting:
                open_taps[key] = now["ns"]
            elif key in open_taps:
                start = open_taps.pop(key)
                if now["ns"]-start<=250*MS:
                    taps.append((start,now["ns"],key))
    for event in row["handlers"]:
        now = event["ns"]
        if event["kind"] == "sprint":
            if pending is not None:
                restart = now if event["active"] else None
        elif event["own"]:
            hits.update(hits=1, crit=event["critical"], override=event["override"], sprint=event["sprint"])
            if pending is not None:
                hits["eligible"] += 1
                if restart is not None and event["sprint"]:
                    hits["reset"] += 1
                    lower = max(pending,restart-250*MS)
                    matching = {key for stamp,key in edges if lower<=stamp<=restart}
                    tap_types = {key for start,end,key in taps if lower<=start<=end<=restart}
                    for key in tap_types:
                        complete_pairs[key] += 1
                    candidates[next(iter(matching)) if len(matching)==1 else
                               "multiple" if matching else "no-matching-edge"] += 1
            pending = now if event["sprint"] else None
            restart = None
    last = None
    jumps = []
    applied = iter([e["ns"] for e in row["wire"] if e["kind"]=="velocity"])
    upcoming = next(applied,None)
    for tick in row["client"]:
        while upcoming is not None and upcoming <= tick["ns"]:
            last, upcoming = upcoming, next(applied,None)
        if tick["jump"] and last is not None and tick["ns"]-last <= 150*MS:
            jumps.append((tick["ns"]-last)/MS)
            last = None
    tap_timing = [r["ns"] for r in d for _ in range(r["taps"])]
    attacks = [r["ns"] for r in row["wire"] if r["kind"]=="AttackIntent"]
    intervals = lambda events: [(b-a)/MS for a,b in zip(events,events[1:])]
    return dict(hits=dict(hits), candidate_edges=dict(candidates), complete_taps=dict(complete_pairs),
                near_velocity_takeoff_ms=jumps,
                tap_intervals_ms=intervals(tap_timing), attack_intervals_ms=intervals(attacks),
                combos=row["stats"].get("own_combos",0), escapes=row["stats"].get("incoming_combo_interruptions",0),
                damage=row["stats"].get("damage_dealt",0), gaps=row["stats"].get("taps_far",0),
                taps=row["stats"].get("taps",0), sent=row["stats"].get("sent",0),
                valid=row["stats"].get("valid_picks",0))


def offline(path):
    for row in read(path):
        decisions = row["decisions"]
        # The opening approach ends at first observed contact. Exclude later disengagements.
        end = next((i for i,d in enumerate(decisions) if d["gap"]<=3.4),len(decisions))
        span = decisions[:end]
        far = [r for r in span if r["gap"]>=6]
        far_metrics = decision_metrics(far)
        far_metrics["sprint_actual"] = sum(r["sprint"] for r in far)
        far_metrics["block_actual"] = sum(r["block"] for r in far)
        opening_end = decisions[end]["ns"] if end<len(decisions) else float("inf")
        opening_packets = Counter(r["kind"] for r in row["wire"] if r["ns"] < opening_end)
        yield dict(**{k: row[k] for k in ("label","mode","distance","rival","seed","side","outcome")},
            reached=end<len(decisions),
            contact_ms=(decisions[end]["ns"]-decisions[0]["ns"])/MS if end<len(decisions) else None,
            far=far_metrics, opening_packets=dict(opening_packets),
            fight=decision_metrics(decisions), combat=combat(row))


def live(path):
    from diagnostics.learned_combat_analysis import groups
    from learning.combat_space import PITCH_COUNTS, YAW_COUNTS, CURRENT_FIELDS
    gap_index = CURRENT_FIELDS.index("horizontal_range_div4")
    records = read(path)
    header = next(records)
    from urllib.parse import urlsplit
    host = urlsplit("//"+header.get("server","")).hostname
    if header.get("type")!="start" or host not in ("localhost","127.0.0.1","::1"):
        raise ValueError("live behavior summary requires a localhost recording")
    known = {}
    applied, wire = defaultdict(list), defaultdict(list)
    for group in groups(records):
        decision, end = group[0], group[-1]
        if len(decision["choices"]) != 9 or len(decision["features"])<=gap_index or decision["tick"]!=end["tick"]:
            continue
        a = decision["choices"]
        aim = next((r["aim"] for r in group if r["type"]=="tick_start" and r.get("aim")),None)
        m = end.get("move_input",{})
        keys = dict(w=a[2]==1,s=a[2]==2,a=a[3]==2,d=a[3]==1,jump=a[4]==1,sprint=a[5]==1,
                    sneak=a[7]==1,use=a[8] in (1,2))
        mode = "sampled" if decision.get("draws") else "greedy"
        name = decision["policy"], mode
        counts = known.setdefault(name,Counter())
        counts.update(decisions=1, requests=a[6], swing=sum(r["type"]=="swing_send" for r in group),
                      attacks=sum(r["type"]=="attack" for r in group))
        counts["key_difference"] += any(end["keys"].get(k)!=v for k,v in keys.items())
        counts["raw_w_held"] += keys["w"]
        counts["applied_forward_positive"] += m.get("forward",0)>0
        if aim is not None:
            prior = applied[name][-1] if applied[name] and not decision.get("reset") else None
            yaw_step = (aim["yaw"]-prior["angle_yaw"]+180)%360-180 if prior else 0
            pitch_step = aim["pitch"]-prior["pitch_after"] if prior else 0
            applied[name].append(dict(ns=end["elapsed_ns"], keys=end["keys"], yaw=yaw_step, pitch=pitch_step,
                angle_yaw=aim["yaw"],pitch_after=aim["pitch"],ground=end["me"]["ground"],taps=a[6]))
        wire[name].extend(r["elapsed_ns"] for r in group if r["type"]=="attack")
        if decision["features"][gap_index]*4>=6 and aim is not None:
            counts.update(far_decisions=1, far_taps=a[6], far_sneak=keys["sneak"], far_jump=keys["jump"],
                          far_use=keys["use"], far_up=aim["pitch"]<=-15,
                          far_abs_yaw=abs(YAW_COUNTS[a[0]])*.15, far_abs_pitch=abs(PITCH_COUNTS[a[1]])*.15)
    for (label,mode), counts in known.items():
        name = label,mode
        input_stats = decision_metrics(applied[name])
        yield dict(file=path.name,label=label,mode=mode,**counts,
                   applied_reversals=input_stats["reversals"], applied_transitions=input_stats["transitions"],
                   held_ms_median={k:median_or_none(v) for k,v in input_stats["closed_holds_ms"].items()},
                   yaw_abs_median=median_or_none(input_stats["abs_yaw"]),
                   pitch_abs_median=median_or_none(input_stats["abs_pitch"]),
                   attack_interval_ms=median_or_none([(b-a)/MS for a,b in zip(wire[name],wire[name][1:])]))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("path",type=Path,nargs="+")
    p.add_argument("--live",action="store_true",help="read previously captured permitted localhost bot telemetry")
    args = p.parse_args()
    for path in args.path:
        for row in (live if args.live else offline)(path):
            print(json.dumps(row,separators=(",",":")))


if __name__ == "__main__":
    main()
