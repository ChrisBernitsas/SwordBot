"""Vanilla Java Edition 1.8.9 knockback for a fresh, successful player hit."""

import math
import struct
from typing import Optional, Tuple

Vec3 = Tuple[float, float, float]
WireVelocity = Tuple[int, int, int]

_PACKET_SCALE = 8000
_PACKET_LIMIT = 3.9
_MIN_SEPARATION_SQUARED = 1e-4


def _float32(value: float) -> float:
    return struct.unpack(">f", struct.pack(">f", value))[0]


_BASE_STRENGTH = _float32(0.4)


def _yaw_direction(yaw_degrees: float) -> Tuple[float, float]:
    # MathHelper samples a 65,536-entry sine table with Java float indices.
    radians = _float32(_float32(_float32(yaw_degrees) * _float32(math.pi)) / 180.0)
    index = _float32(radians * _float32(10430.378))
    sine = int(index) & 65535
    cosine = int(_float32(index + 16384.0)) & 65535
    return (
        -_float32(math.sin(sine * math.pi * 2.0 / 65536.0)),
        _float32(math.sin(cosine * math.pi * 2.0 / 65536.0)),
    )


def melee_knockback(
    attacker_position: Vec3,
    target_position: Vec3,
    target_velocity: Vec3,
    *,
    attacker_yaw: float = 0.0,
    sprinting: bool = False,
    overlap_direction: Optional[Tuple[float, float]] = None,
) -> Vec3:
    """Return target velocity at the server's packet-send point, before encoding.

    Inputs are server state at hit time, in blocks, blocks/tick and degrees.
    The hit must qualify for base knockback. The caller supplies the resolved
    outward X/Z direction when vanilla would sample a near-overlap direction.
    """
    dx = target_position[0] - attacker_position[0]
    dz = target_position[2] - attacker_position[2]
    distance_squared = dx * dx + dz * dz
    if distance_squared < _MIN_SEPARATION_SQUARED:
        if overlap_direction is None:
            raise ValueError("near-overlapping players require an outward X/Z direction")
        dx, dz = overlap_direction
        distance_squared = dx * dx + dz * dz
        if distance_squared == 0.0:
            raise ValueError("overlap direction must have nonzero length")

    distance = _float32(math.sqrt(distance_squared))
    vx, vy, vz = target_velocity
    vx = vx / 2.0 + dx / distance * _BASE_STRENGTH
    vy = min(vy / 2.0 + _BASE_STRENGTH, _BASE_STRENGTH)
    vz = vz / 2.0 + dz / distance * _BASE_STRENGTH

    if sprinting:
        facing_x, facing_z = _yaw_direction(attacker_yaw)
        vx += facing_x * 0.5
        vy += 0.1
        vz += facing_z * 0.5

    return vx, vy, vz


def encode_velocity_packet(velocity: Vec3) -> WireVelocity:
    """Apply S12's component clamp and truncate toward zero to wire integers."""
    x, y, z = (int(max(-_PACKET_LIMIT, min(_PACKET_LIMIT, v)) * _PACKET_SCALE)
               for v in velocity)
    return x, y, z


def decode_velocity_packet(wire_velocity: WireVelocity) -> Vec3:
    """Decode the velocity received by a client before its next movement update."""
    x, y, z = wire_velocity
    return x / _PACKET_SCALE, y / _PACKET_SCALE, z / _PACKET_SCALE
