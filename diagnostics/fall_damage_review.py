"""Pair authoritative fall damage events and check vanilla landing arithmetic."""

import argparse
import json
from pathlib import Path

from physics.damage import PlayerDamageState, resolve_fall_landing
from physics.validate_duel import iter_trace


def state(row):
    return next(s for s in row["states"] if s["id"] == row["player"])


def review(rows, protection_epf):
    pending = {}
    for row in rows:
        kind = row["type"]
        if kind == "fall_damage_begin":
            pending[row["player"]] = row
        elif kind == "fall_damage_end":
            begin = pending.pop(row["player"])
            before, after = state(begin), state(row)
            initial = PlayerDamageState(health=before["health"], hurt_resistant_time=before["resistance"],
                                        max_hurt_resistant_time=before["max_resistance"],
                                        last_damage=before["last_damage"], armor_points=before["armor"],
                                        blocking=before["blocking"], protection_epf=protection_epf)
            predictions = [resolve_fall_landing(initial, before["fall"], protection_draw=draw)
                           for draw in (lambda _:0, lambda n:n-1)]
            low, high = sorted(p.target.health for p in predictions)
            matches = (row["accepted"] == predictions[0].accepted and
                       begin["incoming"] == predictions[0].incoming_damage and
                       low-1e-6 <= after["health"] <= high+1e-6)
            yield dict(begin=begin["seq"], end=row["seq"], tick=row["tick"], entity=row["player"],
                       position=before["pos"], distance=before["fall"], ground=before["ground"],
                       incoming=begin["incoming"], resistance=before["resistance"],
                       accepted=row["accepted"], hp_before=before["health"], hp_after=after["health"],
                       predicted_hp_interval=[low,high], match=matches)
    if pending:
        raise ValueError("trace contains an unmatched fall damage entry")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("trace",type=Path)
    p.add_argument("--protection-epf",type=int,choices=range(26),default=0)
    a = p.parse_args()
    result = list(review(iter_trace(a.trace,1,"shutdown"),a.protection_epf))
    for row in result:
        print(json.dumps(row))
    if not result or not all(row["match"] for row in result):
        p.exit(1,"No fall events or a discrepancy was found. Retain the trace and inspect the movement reports.\n")


if __name__ == "__main__":
    main()
