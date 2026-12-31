"""Vanilla Java Edition 1.8.9 player melee knockback."""

import math
from typing import Callable, Optional, Tuple, Union

from physics._math import Vec3, float32, sin_cos, travel_radians

from physics.combat_rules import CombatRules, VANILLA

WireVelocity = Tuple[int, int, int]

_PACKET_SCALE = 8000
_PACKET_LIMIT = 3.9
_MIN_SEPARATION_SQUARED = 1e-4


def melee_knockback(
    attacker_position: Vec3,
    target_position: Vec3,
    target_velocity: Vec3,
    *,
    attacker_yaw: float = 0.0,
    sprinting: bool = False,
    overlap_direction: Optional[Union[Tuple[float, float], Callable[[], Tuple[float, float]]]] = None,
    rules: CombatRules = VANILLA,
) -> Vec3:
    """Return target velocity at the server's packet-send point, before encoding.

    Inputs are server state at hit time, in blocks, blocks/tick and degrees.
    The hit must qualify for base knockback. The caller supplies the resolved
    outward X/Z direction or a lazy sampler for near-overlapping players.
    """
    dx = target_position[0] - attacker_position[0]
    dz = target_position[2] - attacker_position[2]
    distance_squared = dx * dx + dz * dz
    if distance_squared < _MIN_SEPARATION_SQUARED:
        if overlap_direction is None:
            raise ValueError("near-overlapping players require an outward X/Z direction")
        dx, dz = overlap_direction() if callable(overlap_direction) else overlap_direction
        distance_squared = dx * dx + dz * dz
        if distance_squared == 0.0:
            raise ValueError("overlap direction must have nonzero length")

    distance = float32(math.sqrt(distance_squared))
    vx, vy, vz = target_velocity
    vx = vx / rules.horizontal_divisor + dx / distance * rules.horizontal
    vy = min(vy / rules.vertical_divisor + rules.vertical, rules.vertical_limit)
    vz = vz / rules.horizontal_divisor + dz / distance * rules.horizontal

    velocity = (vx, vy, vz)
    return add_sprint_knockback(velocity, attacker_yaw, rules=rules) if sprinting else velocity


def add_sprint_knockback(velocity: Vec3, attacker_yaw: float, *, rules: CombatRules = VANILLA) -> Vec3:
    """Add the sprint impulse to current motion, with or without base knockback."""
    vx, vy, vz = velocity
    sine, cosine = sin_cos(travel_radians(attacker_yaw))
    return vx - float32(sine * rules.sprint_horizontal), vy + rules.sprint_vertical, vz + float32(cosine * rules.sprint_horizontal)


def encode_velocity_packet(velocity: Vec3) -> WireVelocity:
    """Apply S12's component clamp and truncate toward zero to wire integers."""
    x, y, z = (int(max(-_PACKET_LIMIT, min(_PACKET_LIMIT, v)) * _PACKET_SCALE)
               for v in velocity)
    return x, y, z


def decode_velocity_packet(wire_velocity: WireVelocity) -> Vec3:
    """Decode the velocity received by a client before its next movement update."""
    x, y, z = wire_velocity
    return x / _PACKET_SCALE, y / _PACKET_SCALE, z / _PACKET_SCALE
