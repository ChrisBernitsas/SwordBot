"""Score alternate melee hypotheses on recorded handler inputs without rolling state forward."""

import argparse
from collections import Counter
from dataclasses import replace
import json
from itertools import chain
from pathlib import Path

from physics.combat_rules import CombatRules, REPORTED_HYPOTHESIS, VANILLA
from physics.damage import MeleeAttacker, resolve_melee_attempt
from physics.knockback import encode_velocity_packet, melee_knockback
from physics.native_combat_replay import damage_state, damage_windows, weapon

RULES = {
    "vanilla": VANILLA,
    "horizontal-retention": replace(VANILLA, horizontal_divisor=1.),
    "sprint-lift": replace(VANILLA, sprint_vertical=.07),
    "nine-tick-window": replace(VANILLA, immunity_ticks=9),
    "combined": REPORTED_HYPOTHESIS,
}


def compare(rows, rulesets=RULES):
    stats = {name: Counter() for name in rulesets}
    for a, b, attribute, _, accepted, wire, _, phase, _ in damage_windows(rows):
        if phase is not None and phase["type"] != "round_start":
            continue
        attacker = MeleeAttacker(weapon(a["item"]), a["sprinting"], a["fall"], a["ground"],
                                 attack_attribute=attribute)
        target = damage_state(b)
        overlap = sum((b["pos"][i] - a["pos"][i])**2 for i in (0, 2)) < 1e-4
        for name, rules in rulesets.items():
            hit = resolve_melee_attempt(attacker, target, rules=rules)
            out = stats[name]
            out.update(attempts=1, wrong_acceptance=hit.accepted != accepted,
                       wrong_wire_presence=hit.sends_velocity != (wire is not None))
            if wire is None or not hit.sends_velocity:
                continue
            predicted = encode_velocity_packet(melee_knockback(
                a["pos"], b["pos"], b["motion"], attacker_yaw=a["yaw"], sprinting=hit.sprint_bonus,
                overlap_direction=(1., 0.), rules=rules))
            out.update(compared_y=1, wrong_y=predicted[1] != wire[1])
            if not overlap:
                out.update(compared_xz=1, wrong_xz=predicted[::2] != wire[::2])
                out["max_xz_wire_error"] = max(out["max_xz_wire_error"], *(abs(predicted[i]-wire[i]) for i in (0, 2)))
    return stats


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    args = parser.parse_args()
    with args.trace.open() as stream:
        rows = map(json.loads, stream)
        header = next(rows)
        rulesets = dict(RULES)
        if "combat_rules" in header:
            *coefficients, ticks = header["combat_rules"]
            rulesets["recorded_profile"] = CombatRules(*coefficients, immunity_ticks=int(ticks))
        print(json.dumps(compare(chain((header,), rows), rulesets), indent=2))


if __name__ == "__main__":
    main()
