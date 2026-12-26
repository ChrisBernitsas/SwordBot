"""Compare known-condition, single-opponent recorder sessions to the physics."""

import argparse
import json
import math
from pathlib import Path

from physics.knockback import decode_velocity_packet, encode_velocity_packet, melee_knockback


def compare(path: Path, sprinting: bool) -> None:
    with path.open(encoding="utf-8") as stream:
        rows = [json.loads(line) for line in stream]
    if (not rows or rows[0]["type"] != "start" or rows[0].get("schema") != 2
            or rows[-1]["type"] != "end" or rows[-1].get("reason") != "manual"):
        raise ValueError(f"{path}: expected a closed schema 2 recording")
    target_id = rows[0]["me"]
    relevant = [i for i, row in enumerate(rows)
                if row["type"] in ("hurt", "velocity") and row["id"] == target_id]
    if not relevant or len(relevant) % 2:
        raise ValueError(f"{path}: expected paired target hurt and velocity events")

    print(path.name)
    print("hit  x/z distance  observed wire X/Y/Z  predicted wire X/Y/Z  "
          "observed H    modeled H  X/Z error")
    vertical_matches = 0
    horizontal_matches = 0
    for hit, (hurt, velocity) in enumerate(zip(relevant[::2], relevant[1::2]), 1):
        pre = rows[hurt - 1]
        packet = rows[velocity]
        if (rows[hurt]["type"] != "hurt" or packet["type"] != "velocity"
                or velocity != hurt + 1 or pre["type"] != "tick"
                or len(pre["others"]) != 1 or pre["me"]["id"] != target_id):
            raise ValueError(f"{path}: unexpected event pairing around row {hurt}")
        attacker = pre["others"][0]
        target_position = pre["me"]["pos"]
        attacker_position = attacker["pos"]
        separation = math.hypot(target_position[0] - attacker_position[0],
                                target_position[2] - attacker_position[2])
        predicted = melee_knockback(
            attacker_position, target_position, pre["motion"],
            attacker_yaw=attacker["yaw"], sprinting=sprinting,
        )
        wx, wy, wz = encode_velocity_packet(predicted)
        px, _, pz = decode_velocity_packet((wx, wy, wz))
        wire = tuple(packet["raw"])
        ox, oy, oz = decode_velocity_packet(wire)
        if (ox, oy, oz) != tuple(packet["v"]):
            raise ValueError(f"{path}: raw and decoded packet disagree at row {velocity}")
        vertical_matches += wy == wire[1]
        horizontal_matches += (wx, wz) == (wire[0], wire[2])
        print(f"{hit:3}  {separation:12.5f}  {str(wire):>19}  "
              f"{str((wx, wy, wz)):>20}  {math.hypot(ox, oz):10.6f}  "
              f"{math.hypot(px, pz):11.6f}  {math.hypot(ox - px, oz - pz):9.6f}")
    count = len(relevant) // 2
    print(f"Exact packet matches: Y {vertical_matches}/{count}, X/Z pair "
          f"{horizontal_matches}/{count}\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("condition", choices=("normal", "sprint"))
    parser.add_argument("recordings", type=Path, nargs="+")
    args = parser.parse_args()
    for path in args.recordings:
        compare(path, sprinting=args.condition == "sprint")


if __name__ == "__main__":
    main()
