"""Replay the published localhost windows with both client models."""

import argparse
from collections import Counter, defaultdict
from math import dist, sqrt
from pathlib import Path

from physics.duel import Duel, PlayerSetup, TargetingYaw
from physics.movement import ClientMovement, FlatGround, step_movement
from physics.validate_duel import action, by_id, read_trace, replay


# Server anchor, Lunar anchor, OneClient anchor, ticks from the original reports.
FIRST = (
    (13268, 369, 408, 38), (13393, 494, 533, 34), (13501, 602, 641, 24),
    (15088, 2189, 2228, 30), (15688, 2789, 2828, 42), (17785, 4886, 4925, 35),
    (18760, 5861, 5901, 35), (21820, 8921, 8960, 125), (23289, 10390, 10429, 80),
    (23559, 10660, 10698, 43), (23675, 10776, 10814, 42),
)
FOLLOWUP = (
    (1039, 278, 253, 63), (1240, 479, 454, 63), (2040, 1279, 1253, 28),
    (2082, 1321, 1295, 231), (2816, 2055, 2029, 140), (3550, 2789, 2764, 28),
    (4688, 3927, 3901, 26), (4747, 3986, 3960, 26), (4796, 4035, 4009, 26),
    (4826, 4065, 4039, 16), (5075, 4314, 4288, 66), (5281, 4520, 4495, 24),
    (5321, 4560, 4535, 24), (5355, 4594, 4568, 17), (5593, 4832, 4806, 23),
    (5622, 4861, 4835, 23), (5649, 4888, 4862, 15),
)


def sprint_observations(server, clients):
    """Isolated next-tick motion diagnostic with actual preceding client snapshots."""
    for label, client in zip("AB", clients):
        me = client[0]["me"]
        sends = [row for row in client if row["type"] == "attack"]
        handled = [row for row in server if row["type"] == "attack_begin" and row["player"] == me]
        if [r["target"] for r in sends] != [r["target"] for r in handled]:
            continue
        pairs = {r["seq"]: h for r, h in zip(sends, handled)}
        before = None
        for row in client:
            if row["type"] == "tick":
                before = row
            hit = pairs.get(row["seq"])
            if hit is None or before is None or not before["me"]["sprinting"]:
                continue
            after = next((r for r in client[row["seq"] + 1:] if r["type"] == "tick"), None)
            if after is None or after["tick"] != before["tick"] + 1:
                continue
            interval = client[before["seq"] + 1:after["seq"]]
            if any(r["type"] == "explosion" or (r["type"] == "velocity" and r["id"] == me)
                   for r in interval):
                continue
            end = next(r for r in server[hit["seq"] + 1:] if r["type"] == "attack_end")
            controls = action(after, (), hit["target"], "key", mapped_client=True).movement
            base = ClientMovement(tuple(before["me"]["pos"]), tuple(before["motion"]),
                                  before["me"]["ground"], sprint_ticks=600)
            duel = Duel(PlayerSetup(base), PlayerSetup(ClientMovement((0, 4, 0), (0, 0, 0), True)))
            duel._predict_client_attack(0)
            kwargs = dict(yaw=after["me"]["yaw"], using_item=after["me"]["blocking"])
            old = step_movement(base, controls, FlatGround(4), **kwargs)
            new = step_movement(duel.clients[0].movement, controls, FlatGround(4), **kwargs)
            yield (f"{label} server attack {hit['tick']} client END {before['tick']}→{after['tick']} "
                   f"server sprint {by_id(hit)[me]['sprinting']}→{by_id(end)[me]['sprinting']} "
                   f"client END sprint {before['me']['sprinting']}→{after['me']['sprinting']} "
                   f"isolated motion error {dist(old.velocity, after['motion']):.6g}→"
                   f"{dist(new.velocity, after['motion']):.6g}")


def suite(directory, windows, *, block_source, attack_source, compare_body=False):
    server = read_trace(directory / "server.jsonl", 1, "shutdown")
    clients = tuple(read_trace(directory / name, 2, "manual") for name in ("lunar-main.jsonl", "oneclient-alt.jsonl"))
    print(directory, block_source, attack_source)
    models = [("legacy", False, TargetingYaw.HEAD), ("mapped", True, TargetingYaw.HEAD)]
    if compare_body:
        models.append(("mapped/body", True, TargetingYaw.BODY))
    for label, mapped, yaw in models:
        totals, counts, errors = Counter(), Counter(), defaultdict(list)
        scored = 0
        for *after, ticks in windows:
            metrics, _, count = replay(server, clients, after, ticks, 4, 0, block_source,
                                       attack_source=attack_source, mapped_client=mapped, targeting_yaw=yaw)
            scored += count
            totals.update(metrics.flags)
            counts.update(metrics.counts)
            for name, values in metrics.errors.items():
                errors[name[2:] if name[:2] in ("A ", "B ") else name].extend(values)
        print(f"{label} {scored}/{sum(w[-1] for w in windows)} scored ticks")
        for name in (
            "ordered attack and move handlers per tick", "ordered attack IDs per tick", "ordered S12 wires per tick",
            "same-input damage acceptance", "same-input velocity presence",
        ):
            print(f"{name}: {totals[name]}/{counts[name]}")
        for name, values in sorted(errors.items()):
            print(f"{name}: n={len(values)} RMS={sqrt(sum(v * v for v in values) / len(values)):.6g} "
                  f"max={max(values):.6g}")
    print(*sprint_observations(server, clients), sep="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first", type=Path)
    parser.add_argument("followup", type=Path)
    parser.add_argument("--compare-body", action="store_true")
    args = parser.parse_args()
    suite(args.first, FIRST, block_source="key", attack_source="wire", compare_body=args.compare_body)
    suite(args.followup, FOLLOWUP, block_source="key", attack_source="wire", compare_body=args.compare_body)
    suite(args.followup, FOLLOWUP, block_source="edge", attack_source="edge", compare_body=args.compare_body)


if __name__ == "__main__":
    main()
