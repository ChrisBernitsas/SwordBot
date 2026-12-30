"""Summarize synchronized managed fights and measured human re-entry sequences."""

import argparse
from collections import Counter, defaultdict, deque
import csv
import json
from pathlib import Path

from learning.combat_space import CURRENT_FIELDS, SECOND_NS

ACCEPTED = ("fresh", "override")


def rows(path):
    with path.open() as stream:
        yield from map(json.loads, stream)


def metadata(path):
    with path.open() as stream:
        return {r["round_id"]: r for line in stream if '"type":"round_start"' in line
                for r in [json.loads(line)]}


def summarize_fight(row, role):
    client = row["clients"][role]
    count = Counter(duration_ms=row["duration_ms"])
    count.update(client["samples"])
    count.update({f"policy_{k}": v for k, v in client["policy"].items()})
    count.update(clicks=(client["physical_edges"] if role == "human" else client["policy"].get("attack", 0)),
                 packets=client["packets"], swings=client["swings"], kit_mismatch=client["kit_mismatch"],
                 sprint_ticks=client["sprint_ticks"], lateral=client["lateral_ticks"],
                 lateral_changes=client["lateral_changes"], client_ticks=client["ticks"],
                 w_candidates=client["w_tap_candidates"], jump_resets=client["jump_reset_candidates"])
    attacks = [h for h in row["attacks"] if h["actor"] == role]
    accepted = [h for h in attacks if h["kind"] in ACCEPTED]
    count.update(handlers=len(attacks), accepted=len(accepted), overrides=sum(h["kind"] == "override" for h in accepted),
                 rejected=sum(h["kind"] == "rejected" for h in attacks),
                 no_call=sum(h["kind"] not in (*ACCEPTED, "rejected") for h in attacks),
                 crits=sum(h["critical_signature"] for h in accepted), damage=sum(h["hp_delta"] for h in accepted),
                 sprint_clears=sum(h["sprint_cleared"] for h in accepted),
                 close_restarts=sum(h["sprint_cleared"] and h.get("sprint_restart_after_ms") is not None
                                    and h["sprint_restart_after_ms"] <= 150
                                    for h in accepted),
                 block_after_attack=sum(h.get("block_start_after_ms") is not None and h["block_start_after_ms"] <= 100
                                        for h in accepted),
                 blocked=sum(h["prevented"] > 0 for h in accepted),
                 model_hp_saved=sum(h["prevented"] for h in accepted),
                 same_tick_hits=sum(a["tick"] == b["tick"] for a, b in zip(accepted, accepted[1:])),
                 rapid_hits=sum(b["tick"] - a["tick"] <= 2 for a, b in zip(accepted, accepted[1:])),
                 first=row["first_hit"] is not None and row["first_hit"]["actor"] == role,
                 combos_2=sum(c["hits"] >= 2 and c["actor"] == role for c in row["combos"]["15"]))
    return count


def reentries(excursion):
    for phase in excursion["phases"]:
        if phase["evidence"] != "turn_and_run" or phase["peak_gap"] < 5:
            continue
        start = phase["peak_ms"] - 150
        finish = phase["end_contact_ms"]
        samples = [x for x in excursion["human"] if start <= x["ms"] <= finish and x["gap"] is not None]
        launches = [b for a, b in zip(samples, samples[1:])
                    if b["tick"] == a["tick"] + 1 and a["me"]["ground"] and not b["me"]["ground"]
                    and b["motion"][1] > 0 and b["keys"]["jump"] and b["me"]["sprinting"]
                    and b["command_inward"] > .5]
        follow = [s for s in samples if phase["end_ms"] <= s["ms"]]
        hits = [h for h in excursion["attacks"] if h["kind"] in ACCEPTED and h["seq"] in phase["hit_handlers"]]
        first, launch = (hits or [None])[0], (launches or [None])[0]
        first_human = next((h for h in hits if h["actor"] == "human"), None)
        yield dict(round=excursion["round"], episode=phase["number"], gap=phase["peak_gap"],
                   closed=phase["reclosed"], first=phase["first_accepted"], critical=phase["first_critical"],
                   margin=phase["damage_margin"], launch_gap=launch and launch["gap"],
                   launch_to_first_ms=(first["ms"] - launch["ms"] if first and launch else None),
                   human_critical=bool(first_human and first_human["critical_signature"]),
                   block=any(s["me"]["blocking"] for s in follow), back=any(s["keys"]["s"] for s in follow),
                   bot_closure=phase["closure"]["bot"]["projection"],
                   human_closure=phase["closure"]["human"]["projection"])


def recorded_cadence(path):
    # Recorder event stamps follow inference. Budget features themselves were captured before it.
    window = deque()
    counters = Counter()
    previous_tick = None
    tick_presses = 0
    budget = CURRENT_FIELDS.index("click_budget_left")
    cap = CURRENT_FIELDS.index("click_budget_limit")
    per_tick = CURRENT_FIELDS.index("attack_cap")
    for row in rows(path):
        if row["type"] != "policy_decision" or row.get("policy") not in ("v2a", "v2b"):
            continue
        now, count = row.get("decision_elapsed_ns", row["elapsed_ns"]), row["choices"][6]
        if row["reset"]:
            window.clear()
        if row["tick"] != previous_tick:
            tick_presses = 0
            previous_tick = row["tick"]
        while window and now - window[0] >= SECOND_NS:
            window.popleft()
        visible = row["features"]
        counters.update(decisions=1, budget_violations=count > visible[budget],
                        per_decision_violations=count > visible[per_tick],
                        stamped_decisions="decision_elapsed_ns" in row,
                        timestamp_budget_differences=visible[cap] - len(window) != visible[budget])
        window.extend([now] * count)
        tick_presses += count
        counters["max_tick_presses"] = max(counters["max_tick_presses"], tick_presses)
        counters["max_timestamp_rolling_presses"] = max(counters["max_timestamp_rolling_presses"], len(window))
    return counters


def summarize(folder):
    fits = list(rows(folder / "rounds.jsonl"))
    meta = metadata(folder / "raw/server.jsonl")
    grouped = defaultdict(Counter)
    metrics = defaultdict(Counter)
    all_rtt = set()
    for row in fits:
        m = meta[row["round"]]
        latency = m.get("latency_ms") or {}
        kits = m.get("kits") or {}
        directions = tuple(tuple(latency.get(role, (None, None))) for role in ("human", "bot"))
        equip = tuple(kits.get(role, {}).get("name", "unknown") for role in ("human", "bot"))
        active = bool((row["clients"]["bot"] or {}).get("policy", {}).get("decisions", 0))
        grouped[row["opponent"], directions, equip][row["result"]] += 1
        if row["result"] == "aborted" or not active:
            continue
        all_rtt.add(directions)
        for role in ("human", "bot"):
            values = summarize_fight(row, role)
            for name in ("pooled", row["opponent"]):
                metrics[name, role].update(values)
    eligible = {r["round"] for r in fits if r["result"] != "aborted"
                and (r["clients"]["bot"] or {}).get("policy", {}).get("decisions")}
    cases = [dict(case, opponent=row["opponent"], latency=meta[row["round"]].get("latency_ms"))
             for row in rows(folder / "excursions.jsonl") if row["round"] in eligible for case in reentries(row)]
    with (folder / "live-cells.csv").open("w") as stream:
        fields = ("opponent", "human_out", "human_in", "bot_out", "bot_in", "human_kit", "bot_kit",
                  "human_wins", "human_losses", "draws", "truncated", "aborted")
        writer = csv.writer(stream)
        writer.writerow(fields)
        for (name, directions, kit), wlt in sorted(grouped.items(), key=lambda item: str(item[0])):
            writer.writerow((name, *directions[0], *directions[1], *kit,
                             *(wlt[k] for k in ("win", "loss", "draw", "truncated", "aborted"))))
    with (folder / "reentry-cases.jsonl").open("w") as stream:
        for case in cases:
            print(json.dumps(case), file=stream)
    return dict(rounds=len(fits), active_scored=len(eligible), conditions=len(all_rtt),
                metrics={f"{name}/{role}": data for (name, role), data in metrics.items()},
                turn_run_windows=len(cases), cadence=recorded_cadence(folder / "raw/oneclient.jsonl"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    print(json.dumps(summarize(args.folder), indent=2))


if __name__ == "__main__":
    main()
