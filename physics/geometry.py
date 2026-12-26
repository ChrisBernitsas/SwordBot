"""Shared Minecraft 1.8.9 bounding-box geometry."""

from dataclasses import dataclass
from typing import Optional

from physics._math import Vec3, float32


@dataclass(frozen=True)
class Bounds:
    minimum: Vec3
    maximum: Vec3

    def contains(self, point: Vec3) -> bool:
        return all(low < value < high for low, value, high in zip(self.minimum, point, self.maximum))

    def expanded(self, margin: float, *, vertical: Optional[float] = None) -> "Bounds":
        x, y, z = self.minimum
        u, v, w = self.maximum
        rise = margin if vertical is None else vertical
        return Bounds((x - margin, y - rise, z - margin), (u + margin, v + rise, w + margin))

    def intersects(self, other: "Bounds") -> bool:
        """Test strict interior overlap on all three axes."""
        return all(a < d and b > c for a, b, c, d in
                   zip(self.minimum, self.maximum, other.minimum, other.maximum))


def player_bounds(feet: Vec3, *, width: float = 0.6, height: float = 1.8) -> Bounds:
    """Player box at its supplied feet position."""
    x, y, z = feet
    radius = float32(width) / 2.0
    return Bounds((x - radius, y, z - radius), (x + radius, y + float32(height), z + radius))
