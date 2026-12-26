"""One vanilla 1.8.9 player push scan, separate from terrain movement."""

import math
from dataclasses import dataclass
from typing import Optional, Tuple

from physics._math import Vec3, float32
from physics.geometry import Bounds, player_bounds

_SCAN_MARGIN = float32(0.2)
_MIN_HORIZONTAL_OFFSET = float32(0.01)
_PUSH_STRENGTH = float32(0.05)


@dataclass(frozen=True)
class CollisionBody:
    """A player's position and motion in the world performing the scan.

    Set pushable false for a neighbor excluded by the non-spectator or
    canBePushed filters. An explicit box can represent a different pose.
    """

    feet: Vec3
    velocity: Vec3
    bounds: Optional[Bounds] = None
    pushable: bool = True
    no_clip: bool = False
    collision_reduction: float = 0.0

    @property
    def box(self) -> Bounds:
        return self.bounds if self.bounds is not None else player_bounds(self.feet)


def within_push_range(updating: Bounds, neighbor: Bounds) -> bool:
    """Test the neighbor against the updating player's expanded scan box."""
    return updating.expanded(_SCAN_MARGIN, vertical=0.0).intersects(neighbor)


def resolve_player_push(
    updating: CollisionBody,
    neighbor: CollisionBody,
    *,
    server_side: bool,
) -> Tuple[Vec3, Vec3]:
    """Return both velocities after one distinct-player scan, in argument order.

    Call after the updating player's travel. Use authoritative positions and
    motion on the server. The local client skips this scan. The caller owns the
    order of later scans, movement packets and melee attacks. Mounts are outside
    the scoped two-player arena.
    """
    unchanged = updating.velocity, neighbor.velocity
    if not server_side or updating.no_clip or neighbor.no_clip or not neighbor.pushable:
        return unchanged
    if not within_push_range(updating.box, neighbor.box):
        return unchanged

    # collideWithEntity calls applyEntityCollision on the neighbor.
    dx = updating.feet[0] - neighbor.feet[0]
    dz = updating.feet[2] - neighbor.feet[2]
    largest_offset = max(abs(dx), abs(dz))
    if largest_offset < _MIN_HORIZONTAL_OFFSET:
        return unchanged

    root = float32(math.sqrt(largest_offset))
    scale = min(1.0, 1.0 / root)
    reduction = float32(1.0 - float32(neighbor.collision_reduction))
    push_x = (dx / root) * scale * _PUSH_STRENGTH * reduction
    push_z = (dz / root) * scale * _PUSH_STRENGTH * reduction

    ux, uy, uz = updating.velocity
    nx, ny, nz = neighbor.velocity
    return (ux + push_x, uy, uz + push_z), (nx - push_x, ny, nz - push_z)
