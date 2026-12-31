"""Compare the original V2A/B and A223/B223 using frozen localhost captures."""

import argparse
from collections import Counter, defaultdict
import csv
from math import hypot
from pathlib import Path

from diagnostics.combat_analysis import state
from diagnostics.human_reentry import excursions, rounds
from diagnostics.live_session_review import rows
from learning.combat_space import CURRENT_FIELDS, PITCH_COUNTS, YAW_COUNTS

ARCHIVES = (
    ("original", "v2-live-review", "live-rounds.jsonl", "server-duel.PUMWZFvh.jsonl", "oneclient-1798605*.jsonl"),
    ("resident", "resident-live-followup", "rounds.jsonl", "server.jsonl", "oneclient.jsonl"),
)
FIELDS = {name: CURRENT_FIELDS.index(name) for name in (
    "horizontal_range_div4", "own_pitch_div90", "aim_pitch_error_div90",
    "ground_jump_if_pressed", "click_budget_limit",
)}
LABELS = {"original": {"v2a": "V2A 39M", "v2b": "V2B 40M"}, "resident": {"v2a": "A223", "v2b": "B223"}}


def round_key(marker):
    return marker["session_id"], marker["round_id"]


def decision_counts(events, alias, sampled):
    counts, previous = Counter(), None
    caps = set()
    for event in events:
        if event["type"] != "policy_decision":
            continue
        if event["policy"] != alias or (event.get("draws") is not None) != sampled:
            raise ValueError("recorded decision disagrees with the round's policy or inference mode")
        feature = {name: event["features"][i] for name, i in FIELDS.items()}
        caps.add(feature["click_budget_limit"])
        yaw, pitch, forward, strafe, jump, sprint, clicks, sneak, use = event["choices"]
        far = feature["horizontal_range_div4"] * 4 >= 5
        counts.update(decisions=1, presses=clicks)
        if far:
            up = feature["own_pitch_div90"] <= -15 / 90
            eligible = feature["ground_jump_if_pressed"] > 0
            counts.update(far=1, far_up=up, far_up_off_target=up and feature["aim_pitch_error_div90"] > 10/90,
                          far_large_yaw=abs(YAW_COUNTS[yaw]) >= 300, far_large_pitch=abs(PITCH_COUNTS[pitch]) >= 100,
                          far_forward=forward == 1, far_sneak=bool(sneak), far_block=use in (1, 2),
                          far_jump=bool(jump), far_jump_ineligible=bool(jump) and not eligible,
                          far_presses=clicks, far_click_decisions=clicks > 0)
            if previous and event["tick"] == previous[0] + 1 and not event["reset"]:
                counts.update(far_pair=1, far_gait_changes=(forward, strafe, sprint) != previous[1:])
        previous = (event["tick"], forward, strafe, sprint) if far else None
    if len(caps) != 1:
        raise ValueError(f"expected one observed click budget, got {caps}")
    return counts, int(caps.pop())


def camera_counts(events, target):
    counts, previous = Counter(), None
    for event in events:
        if event["type"] != "tick":
            continue
        own = event["me"]
        foe = next((p for p in event["others"] if p["id"] == target), None)
        if foe is None or hypot(own["pos"][0]-foe["pos"][0], own["pos"][2]-foe["pos"][2]) < 5:
            previous = None
            continue
        if previous and event["tick"] == previous["tick"]+1:
            yaw = (own["yaw"]-previous["me"]["yaw"]+180) % 360-180
            pitch = own["pitch"]-previous["me"]["pitch"]
            counts.update(far_camera_pairs=1, actual_large_yaw=abs(yaw) >= 44.999,
                          actual_large_pitch=abs(pitch) >= 14.999)
        previous = event
    return counts


def pursuit_counts(events, human, bot):
    frames = []
    for event in events:
        if event["type"] == "tick_end":
            h, b = (state(event, i)["pos"] for i in (human, bot))
            frames.append(dict(human=h, bot=b, gap=hypot(h[0]-b[0], h[2]-b[2]), tick=event["tick"]))
    counts = Counter()
    for a, z in zip(frames, frames[1:]):
        if a["gap"] < 5 or z["tick"] != a["tick"] + 1:
            continue
        x, y = ((a["human"][i]-a["bot"][i]) / a["gap"] for i in (0, 2))
        away = sum((z["human"][i]-a["human"][i])*u for i,u in ((0,x),(2,y)))
        if away <= .05:
            continue
        inward = sum((z["bot"][i]-a["bot"][i])*u for i,u in ((0,x),(2,y)))
        counts.update(receding=1, pursued=inward > .05, narrowed=a["gap"]-z["gap"] > .02,
                      progress_blocks=inward, net_closure_blocks=a["gap"]-z["gap"])
    for a, z, reclosed in excursions(frames):
        if max(f["gap"] for f in frames[a:z+1]) >= 5:
            counts.update(excursions=1, reclosed=reclosed)
    return counts


def summarize(root):
    for era, folder, report, server, clients in ARCHIVES:
        directory = root / folder
        reports = {(r["session"],r["round"]):r for r in rows(directory / report)}
        index = {}
        for path in sorted((directory / "raw").glob(clients)):
            for start, events, _ in rounds(path):
                key = round_key(start["round"])
                if key in index:
                    raise ValueError(f"duplicate client round {key}")
                index[key] = events
        for start, events, end in rounds(directory / "raw" / server):
            key = round_key(start)
            row = reports.pop(key)
            alias, mode = start["opponent"].split("-",1)
            result = dict(model=LABELS[era][alias], mode=mode, round=start["round_id"],
                          session=key[0], distance=start["distance"], result=row["result"],
                          duration_ms=row["duration_ms"], kit_mismatch_samples=sum(row["server_kit_mismatch"].values()))
            if row["result"] != end["result"]:
                raise ValueError(f"server and reviewed outcome disagree at {key}")
            if era == "original":
                direct = row["connections"]["bot"].endswith(":25565")
                result.update(latency="direct" if direct else "proxy; reported 40 ms", human_rtt=0 if direct else "",
                              bot_rtt=0 if direct else "", human_out=0 if direct else "", human_in=0 if direct else "",
                              bot_out=0 if direct else "", bot_in=0 if direct else "",
                              human_kit="full-diamond/diamond sword", bot_kit="full-diamond/diamond sword")
            else:
                for side in ("human","bot"):
                    out, inbound = start["latency_ms"][side]
                    result.update({f"{side}_out":out, f"{side}_in":inbound, f"{side}_rtt":out+inbound,
                                   f"{side}_kit":start["kits"][side]["name"]})
                result["latency"] = "configured proxy"
            result["cap"] = start.get("bot_cps")
            if row["result"] != "aborted" and key in index:
                counts, cap = decision_counts(index[key],alias,mode=="sampled")
                if result["cap"] is not None and result["cap"] != cap:
                    raise ValueError(f"recorded click budget disagrees at {key}")
                result["cap"] = cap
                counts.update(camera_counts(index[key],start["human_entity"]))
                counts.update(pursuit_counts(events,start["human_entity"],start["bot_entity"]))
                samples = row["clients"]["bot"]["samples"]
                counts.update(far_client_tick_pairs=samples["far"],
                              far_sprint_jump_candidates=samples["far_sprint_jump_candidates"],
                              human_presses=row["clients"]["human"]["physical_edges"])
                for side in ("human","bot"):
                    matched = [h["send_to_handle_ms"] for h in row["attacks"]
                               if h["actor"] == side and h.get("send_to_handle_ms") is not None]
                    counts.update({f"{side}_matched_attacks":len(matched), f"{side}_handler_delay_ms":sum(matched)})
                result.update(counts)
            elif row["result"] != "aborted":
                raise ValueError(f"missing scored client round {key}")
            yield result
        if reports:
            raise ValueError("reviewed round absent from server capture")


def rate(count, numerator, denominator, scale=100):
    return scale*count[numerator]/count[denominator] if count[denominator] else None


def grouped(data, fields):
    groups = defaultdict(list)
    for row in data:
        groups[tuple(row[f] for f in fields)].append(row)
    for key, group in sorted(groups.items()):
        count = Counter()
        for r in group:
            count[r["result"]] += 1  # Server outcome is in the human perspective.
            if r["result"] == "aborted":
                continue
            for field, value in r.items():
                if field not in fields and isinstance(value, (int,float)) and field not in ("round","distance","cap"):
                    count[field] += value
        outcomes = count["win"]+count["loss"]+count["draw"]
        yield dict(zip(fields,key), bot_wins=count["loss"], human_wins=count["win"], draws=count["draw"],
                   aborts=count["aborted"], bot_win_pct=100*count["loss"]/outcomes if outcomes else None,
                   bot_actual_cps=rate(count,"presses","duration_ms",1000),
                   human_actual_cps=rate(count,"human_presses","duration_ms",1000),
                   **{f"{side}_mean_attack_send_to_handle_ms":rate(count,f"{side}_handler_delay_ms",f"{side}_matched_attacks",1)
                      for side in ("human","bot")},
                   decisions=count["decisions"], far=count["far"], receding=count["receding"], excursions=count["excursions"],
                   **{f"{k}_per100_far":rate(count,k,"far") for k in (
                       "far_up","far_up_off_target","far_large_yaw","far_large_pitch","far_sneak","far_block",
                       "far_jump","far_jump_ineligible","far_presses","far_click_decisions","far_forward")},
                   actual_large_yaw_per100_far_pairs=rate(count,"actual_large_yaw","far_camera_pairs"),
                   actual_large_pitch_per100_far_pairs=rate(count,"actual_large_pitch","far_camera_pairs"),
                   far_sprint_jump_per100_far_ticks=rate(count,"far_sprint_jump_candidates","far_client_tick_pairs"),
                   gait_changes_per100_far_pairs=rate(count,"far_gait_changes","far_pair"),
                   pursuit_pct=rate(count,"pursued","receding"), net_gap_closure_pct=rate(count,"narrowed","receding"),
                   projected_bot_blocks_per_receding_tick=rate(count,"progress_blocks","receding",1),
                   excursion_recontact_pct=rate(count,"reclosed","excursions"))


def write(path, data):
    columns = dict.fromkeys(k for row in data for k in row)
    with path.open("x", newline="") as stream:
        writer = csv.DictWriter(stream, columns)
        writer.writeheader()
        writer.writerows(data)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path, help="out directory containing source captures")
    p.add_argument("output", type=Path)
    a = p.parse_args()
    data = list(summarize(a.root))
    a.output.mkdir()
    write(a.output/"rounds.csv",data)
    fields = ("model","mode")
    conditions = (*fields,"cap","latency","human_out","human_in","bot_out","bot_in","human_kit","bot_kit","distance")
    write(a.output/"conditions.csv",list(grouped(data,conditions)))
    write(a.output/"behavior.csv",list(grouped(data,fields)))


if __name__ == "__main__":
    main()
