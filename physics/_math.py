"""Numeric operations used by the mapped 1.8.9 movement and knockback code."""

import math
import struct
from typing import Tuple

Vec3 = Tuple[float, float, float]


def float32(value: float) -> float:
    return struct.unpack(">f", struct.pack(">f", value))[0]


def sin_cos(radians: float) -> Tuple[float, float]:
    """Evaluate the two float entries selected from MathHelper's sine table."""
    index = float32(radians * float32(10430.378))
    sine = int(index) & 65535
    cosine = int(float32(index + 16384.0)) & 65535
    return (
        float32(math.sin(sine * math.pi * 2.0 / 65536.0)),
        float32(math.sin(cosine * math.pi * 2.0 / 65536.0)),
    )


def travel_radians(yaw_degrees: float) -> float:
    return float32(float32(float32(yaw_degrees) * float32(math.pi)) / 180.0)
