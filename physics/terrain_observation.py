"""Opt-in client terrain observations, independent of frozen policy schemas."""

from dataclasses import dataclass
from math import floor
from typing import Callable

from physics._math import Vec3
from physics.movement import FlatGround
from physics.terrain import Terrain

TERRAIN_SCHEMA = "local-floor-v1"
MAX_RADIUS = 16


def patch_width(radius: int) -> int:
    if type(radius) is not int or not 0 <= radius <= MAX_RADIUS:
        raise ValueError(f"terrain radius must be in [0, {MAX_RADIUS}]")
    return 4 + 2 * (2 * radius + 1)**2


@dataclass(frozen=True)
class FloorPatch:
    """Header: subcell X/Z, known surface Y minus feet Y, has known solid.

    Cells are absolute-world aligned, Z major then X. Each pair is (known,
    solid). A hidden cell is (0,0); a known hole is (1,0).
    """

    radius: int
    values: tuple[float, ...]


def floor_patch(world: Terrain | FlatGround, client_feet: Vec3, radius: int, *,
                loaded: Callable[[int, int], bool] | None = None) -> FloorPatch:
    patch_width(radius)
    x, y, z = client_feet
    bx, bz = floor(x), floor(z)
    cells = []
    has_floor = False
    for dz in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            known = loaded is None or loaded(bx+dx, bz+dz)
            solid = known and (isinstance(world, FlatGround) or world.solid_cell(bx+dx, world.height-1, bz+dz))
            has_floor |= solid
            cells.extend((float(known), float(solid)))
    return FloorPatch(radius, (x-bx, z-bz, world.height-y if has_floor else 0., float(has_floor), *cells))


@dataclass(frozen=True)
class TacticalGoal:
    """Scenario-supplied task context at a decision boundary."""
    kind: str
    target_position: Vec3 | None = None
    target_entity: int | None = None


@dataclass(frozen=True)
class ClientWorldPercepts:
    """Optional channels with independent versioning and visibility contracts.

    Future adapters populate blocks, entities and inventory from client state.
    Unknown channels are absent. No authoritative world object is exposed.
    """
    floor: FloorPatch | None = None
    goal: TacticalGoal | None = None
