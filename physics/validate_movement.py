"""Replay passive target motion from controlled localhost velocity recordings."""

import argparse
import json
import math
from pathlib import Path

from physics.movement import ClientMovement, FlatGround, MovementInput, apply_velocity_packet, step_movement


def compare(path: Path, world: FlatGround) -> None:
    with path.open(encoding="utf-8") as stream:
        rows = [json.loads(line) for line in stream]
    if (not rows or rows[0]["type"] != "start" or rows[0].get("schema") != 2
            or rows[-1]["type"] != "end" or rows[-1].get("reason") != "manual"):
        raise ValueError(f"{path}: expected a closed schema 2 recording")

    target_id = rows[0]["me"]
    position_errors, velocity_errors = [], []
    ground_mismatches = 0
    hits = 0
    print(path.name)
    print("hit  ticks  landing actual/model  first position error  "
          "max position error  max velocity error")
    for index, packet in enumerate(rows):
        if packet["type"] != "velocity" or packet["id"] != target_id:
            continue
        pre = rows[index - 2]
        hurt = rows[index - 1]
        if (hurt["type"] != "hurt" or hurt["id"] != target_id or pre["type"] != "tick"
                or pre["me"]["id"] != target_id or not pre["me"]["ground"]
                or pre["me"]["sprinting"] or any(pre["keys"].values())):
            raise ValueError(f"{path}: expected a passive grounded target at event {index}")
        state = ClientMovement(tuple(pre["me"]["pos"]), tuple(pre["motion"]), on_ground=True)
        state = apply_velocity_packet(state, tuple(packet["raw"]))
        errors, motion_errors = [], []
        actual_landing = predicted_landing = None
        settled = False
        for sample in rows[index + 1:]:
            if (sample["type"] != "tick" or sample["me"]["id"] != target_id
                    or any(sample["keys"].values())):
                break
            if sample["tick"] != pre["tick"] + len(errors) + 1:
                raise ValueError(f"{path}: nonconsecutive client tick at event {sample['seq']}")
            state = step_movement(state, MovementInput(), world, yaw=sample["me"]["yaw"])
            errors.append(math.dist(state.position, sample["me"]["pos"]))
            motion_errors.append(math.dist(state.velocity, sample["motion"]))
            ground_mismatches += sample["me"]["ground"] != state.on_ground
            if actual_landing is None and sample["me"]["ground"]:
                actual_landing = len(errors)
            if predicted_landing is None and state.on_ground:
                predicted_landing = len(errors)
            if sample["me"]["ground"] and sample["motion"][0] == sample["motion"][2] == 0:
                settled = True
                break
        if not settled:
            raise ValueError(f"{path}: passive trajectory did not reach rest at event {index}")
        hits += 1
        position_errors.extend(errors)
        velocity_errors.extend(motion_errors)
        print(f"{hits:3}  {len(errors):5}  {actual_landing:6}/{str(predicted_landing):<6}  "
              f"{errors[0]:20.8f}  {max(errors):18.8f}  {max(motion_errors):18.8f}")
    if not hits:
        raise ValueError(f"{path}: no target velocity packets found")
    print(f"{hits} hits, {len(position_errors)} ticks, {ground_mismatches} grounded mismatches")
    for label, errors in (("position", position_errors), ("velocity", velocity_errors)):
        rms = math.sqrt(sum(error * error for error in errors) / len(errors))
        print(f"{label} Euclidean error: RMS {rms:.8f}, max {max(errors):.8f}")
    print()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--floor-height", required=True, type=float)
    parser.add_argument("--slipperiness", type=float, default=0.6)
    parser.add_argument("recordings", nargs="+", type=Path)
    args = parser.parse_args()
    world = FlatGround(args.floor_height, args.slipperiness)
    for path in args.recordings:
        compare(path, world)


if __name__ == "__main__":
    main()
