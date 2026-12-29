"""Summarize the bounded pilot without opening the promotion holdout."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from random import Random
from statistics import mean, median


def score(row):
    return row["win"] + .5 * row["timeouts"]


def divide(n, d):
    return n / d if d else None


def summary(rows):
    if not rows:
        return {}
    stats = defaultdict(float)
    for row in rows:
        for key, value in row["stats"].items():
            stats[key] += value
    return dict(n=len(rows), win=mean(r["win"] for r in rows), score=mean(map(score, rows)),
                timeouts=mean(r["timeouts"] for r in rows), mean_ticks=mean(r["ticks"] for r in rows),
                damage_dealt=stats["damage_dealt"]/len(rows), damage_taken=stats["damage_taken"]/len(rows),
                mean_gap=divide(stats["range_sum"], sum(r["ticks"] for r in rows)),
                first_contact_share=mean("first_contact" in r["stats"] for r in rows),
                first_contact_ticks=median([r["stats"]["first_contact"] for r in rows if "first_contact" in r["stats"]])
                    if stats["first_contact"] else None,
                metrics=dict(stats), first_hit_share=mean("first_hit" in r["stats"] for r in rows),
                pursue_share=divide(stats["pursuing"], stats["flee_ticks"]),
                closing_share=divide(stats["closing_flee"], stats["flee_ticks"]),
                reentry_rate=divide(stats["reentries"], stats["exits"]),
                reentry_delay=divide(stats["reentry_ticks"], stats["reentries"]),
                angle_aligned_far=divide(stats["far_aligned"], stats["far"]),
                tap_pick_rate=divide(stats["valid_picks"], stats["taps"]),
                out_of_range_taps=divide(stats["taps_far"], stats["taps"]),
                taps_per_client_second=divide(stats["taps"]*20, stats["decisions"]),
                takeoffs_per_decision=divide(stats["takeoffs"], stats["decisions"]),
                sprint_takeoff_share=divide(stats["sprint_takeoffs"], stats["takeoffs"]),
                jump_near_velocity_share=divide(stats["takeoff_near_velocity"], stats["takeoffs"]),
                block_share=divide(stats["block"], stats["decisions"]),
                sprint_after_attack_per_send=divide(stats["sprint_after_attack"], stats["sent"]),
                critical_share=divide(stats["criticals"], stats["accepted"]),
                yaw_wide_share=divide(stats["yaw_over_27"], stats["decisions"]))


def stratify(rows, classifier):
    groups = defaultdict(list)
    for row in rows:
        groups[classifier(row)].append(row)
    return {label: summary(group) for label, group in groups.items()}


def armor_group(row):
    own, other = (player[0] for player in row["kit"])
    delta = own-other
    return ("severe_deficit" if delta <= -7 else "deficit" if delta < 0 else "equal" if delta == 0 else "advantage")


def latency_group(row):
    own, other = row["rtt"]
    return ("own_slower" if own-other >= 40 else "rival_slower" if other-own >= 40
            else "both_below_40" if max(own, other) < 40 else "other")


def paired_delta(a, b):
    """Cluster seats and repetitions of one geometry seed for a descriptive interval."""
    left = defaultdict(list)
    right = defaultdict(list)
    for dst, rows in ((left, a), (right, b)):
        for r in rows:
            dst[(r["seed"], r["side"], r["rival"])].append(score(r))
    grouped = defaultdict(list)
    for key in left.keys() & right.keys():
        grouped[key[0]].append(mean(left[key])-mean(right[key]))
    values = [mean(row) for _, row in sorted(grouped.items())]
    if len(values) < 2:
        return {}
    rng = Random(846)
    draws = sorted(mean(rng.choices(values, k=len(values))) for _ in range(4000))
    return dict(delta=mean(values), interval=[draws[100], draws[-101]], scenarios=len(values))


def read(path):
    with path.open() as stream:
        return [json.loads(l) for l in stream]


def run(folder):
    progress = read(folder / "progress.jsonl")
    evaluation = read(folder / "evaluation.jsonl")
    extra = folder / "crossed-evaluation.jsonl"
    if extra.exists():
        evaluation.extend(read(extra))
    updates = defaultdict(list)
    for r in progress:
        if r["kind"] == "update":
            updates[r["arm"], r["seed"]].append(r)
    groups = defaultdict(list)
    for r in evaluation:
        groups[r["label"], r["arm"], r["mode"], r["ticks"], r["rival_arm"]].extend(r["rows"])
    data = {"finished": next((r for r in reversed(progress) if r["kind"] == "finished"), None),
            "progress": [], "curves": [], "end": [], "paired": [], "efficiency": []}
    for (arm, seed), seq in updates.items():
        last = seq[-1]
        opponents = Counter(x for r in seq for x in r["rivals"])
        data["progress"].append(dict(arm=arm, seed=seed, ticks=last["ticks"], seconds=last["sec"],
            active_ticks_per_second=last["ticks"]/last["sec"], updates=len(seq), opponents=opponents,
            max_joint_error=max((r.get("parity", 0) for r in seq), default=0),
            train_wins=sum(r["result"]["win"]*r["result"]["n"] for r in seq),
            train_duels=sum(r["result"]["n"] for r in seq)))
    for key, rows in groups.items():
        label, arm, mode, tick, rival = key
        if label in ("monitor", "foundation"):
            data["curves"].append(dict(label=label, arm=arm, mode=mode, ticks=tick, aggregate=summary(rows),
                                       by_rival=stratify(rows, lambda r: r["rival"])))
        else:
            data["end"].append(dict(label=label, arm=arm, mode=mode, ticks=tick, rival=rival,
                aggregate=summary(rows), by_rival=stratify(rows, lambda r: r["rival"]),
                by_band=stratify(rows, lambda r: r["band"]), by_armor=stratify(rows, armor_group),
                by_latency=stratify(rows, latency_group),
                close_retention=summary([r for r in rows if r["band"] == "close"])))
    final_tick = data["finished"]["common_ticks"] if data["finished"] else None
    if final_tick:
        for arm in ("B", "C", "D"):
            start = groups["monitor", "A" if arm == "B" else arm, "sampled", 0, None]
            end = groups["monitor", arm, "sampled", final_tick, None]
            if not start or not end:
                continue
            updates_at = [r for (name, _), seq in updates.items() if name == arm
                          for r in seq if r["ticks"] == final_tick]
            seconds = mean(r["sec"] for r in updates_at)
            delta = mean(r["win"] for r in end) - mean(r["win"] for r in start)
            data["efficiency"].append(dict(arm=arm, win_points_change=delta*100,
                win_points_per_million_ticks=delta*100*1_000_000/final_tick,
                win_points_per_active_minute=delta*100*60/seconds,
                win_points_per_elapsed_pilot_minute=delta*100*60/data["finished"]["wall_seconds"]))
        for bank in ("final-bank", "crossed"):
            for mode in ("sampled", "greedy"):
                for a, b in (("B", "A"), ("C", "A"), ("D", "A"), ("C", "B")):
                    left = groups[bank, a, mode, final_tick, None]
                    right = groups[bank, b, mode, 0 if b == "A" else final_tick, None]
                    if left and right:
                        data["paired"].append(dict(bank=bank, mode=mode, left=a, right=b,
                                                   **paired_delta(left, right)))
    return data


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("run", type=Path)
    args = p.parse_args()
    print(json.dumps(run(args.run), indent=2))


if __name__ == "__main__":
    main()
