"""Isolated checks against saved localhost movement and damage captures."""

import argparse
from collections import defaultdict
from dataclasses import replace
from math import hypot
from pathlib import Path
from statistics import median

from physics.damage import HitKind, classify_hit, mitigate_melee_damage
from physics.movement import ClientMovement, FlatGround, MovementInput, step_movement
from physics.trace_timing import packet_pairs
from physics.validate_duel import by_id, damage_state, read_trace


def movement_checks(rows):
    prior = None
    sneaking = impulse = False
    for row in rows:
        kind = row["type"]
        if kind == "action" and row["action"] in ("START_SNEAKING", "STOP_SNEAKING"):
            sneaking = row["action"] == "START_SNEAKING"
        if kind in ("explosion", "attack") or (kind == "velocity" and row["id"] == rows[0]["me"]):
            impulse = True
        if kind != "tick":
            continue
        me, keys = row["me"], row["keys"]
        blocked = me["blocking"]
        if (prior is not None and row["tick"] == prior["tick"] + 1 and not impulse
                and me["ground"] and prior["me"]["ground"] and not keys["jump"]
                and abs(me["pos"][1] - 4) < 1e-5 and abs(prior["me"]["pos"][1] - 4) < 1e-5
                and (sneaking or blocked)
                and (keys["w"] != keys["s"] or keys["a"] != keys["d"])):
            state = ClientMovement(tuple(prior["me"]["pos"]), tuple(prior["motion"]), True,
                                   sprint_ticks=600 if prior["me"]["sprinting"] else 0)
            controls = MovementInput(keys["w"], keys["s"], keys["a"], keys["d"],
                                     sprint=keys["sprint"], sneak=sneaking)
            label = "sneak+block" if sneaking and blocked else "sneak" if sneaking else "block"

            def error(control, use):
                motion = step_movement(state, control, FlatGround(4), yaw=me["yaw"], using_item=use).velocity
                return hypot(motion[0] - row["motion"][0], motion[2] - row["motion"][2])

            yield label, row["tick"], error(replace(controls, sneak=False), False), error(controls, blocked)
        prior, impulse = row, False


def damage_checks(server):
    before = None
    for row in server:
        if row["type"] == "damage_begin":
            before = row
        if row["type"] != "damage_end" or before is None:
            continue
        player = row["player"]
        start = damage_state(by_id(before)[player])
        if start.blocking:
            raw = before["incoming"]
            hit = classify_hit(start, raw)
            mitigated = 0.0
            if hit is not HitKind.REJECTED:
                delta = raw if hit is HitKind.FRESH else raw - start.last_damage
                mitigated = mitigate_melee_damage(delta, blocking=True, armor_points=start.armor_points)
            actual = start.health - by_id(row)[player]["health"]
            yield row["tick"], actual, min(start.health, mitigated)
        before = None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("timing", type=Path, help="the targeted localhost timing capture")
    parser.add_argument("movement", type=Path, nargs="+", help="client JSONL files with usable ground motion")
    args = parser.parse_args()
    server = read_trace(args.timing / "server.jsonl", 1, "shutdown")
    for file in ("lunar-main.jsonl", "oneclient-alt.jsonl"):
        rows = read_trace(args.timing / file, 2, "manual")
        paired = packet_pairs(rows, server, outbound=True)
        if paired is None:
            raise ValueError(f"{file}: no unique outgoing alignment")
        print(file, {kind: sum(row[0] == kind for row in paired) for kind in ("use", "release")})
    for tick, actual, predicted in damage_checks(server):
        print(f"server tick {tick} blocked HP loss measured {actual:g}, predicted {predicted:g}")
    for file in args.movement:
        groups = defaultdict(list)
        for kind, tick, baseline, predicted in movement_checks(read_trace(file, 2, "manual")):
            groups[kind].append((tick, baseline, predicted))
        for kind, samples in groups.items():
            ticks, baseline, predicted = zip(*samples)
            print(f"{file.name} {kind}: {len(samples)} ticks from {ticks[0]} through {ticks[-1]}, "
                  f"horizontal motion error median {median(baseline):.6f} → {median(predicted):.6f}, "
                  f"max {max(baseline):.6f} → {max(predicted):.6f} blocks/tick")


if __name__ == "__main__":
    main()
