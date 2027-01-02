"""Opt-in client terrain observations, independent of frozen policy schemas."""

from dataclasses import dataclass
from math import ceil, floor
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


VOXEL_SCHEMA = "local-voxels-v1"


def voxel_width(radius: int) -> int:
    if type(radius) is not int or not 0 <= radius <= 8:
        raise ValueError("voxel radius must be in [0, 8]")
    return 3 + 10 * (2*radius+1)**2


def voxel_patch(world: Terrain | FlatGround, feet: Vec3, radius: int, *,
                known: Callable[[int, int, int], bool] | None = None) -> tuple[float, ...]:
    """Subcell XYZ, then (known, solid) pairs in Y/Z/X order, Y offsets -2..2.

    The mapper can supply a client-known mask. A fully loaded static map uses
    its immutable block volumes. Unknown and known empty voxels differ.
    """
    voxel_width(radius)
    x, y, z = map(floor, feet)
    values = [feet[0]-x, feet[1]-y, feet[2]-z]
    for dy in range(-2,3):
        for dz in range(-radius,radius+1):
            for dx in range(-radius,radius+1):
                cell = x+dx,y+dy,z+dz
                visible = known is None or known(*cell)
                solid = visible and (cell[1] < world.height if isinstance(world, FlatGround)
                                     else world.solid_cell(*cell))
                values.extend((float(visible),float(solid)))
    return tuple(values)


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
    voxels: tuple[float, ...] | None = None


MULTISCALE_SCHEMA = "multiscale-support-v1"
DIRECTIONS = ((0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1))
NEAR_STEPS = (2, 4, 6, 8, 12, 16)
FAR_STEPS = (24, 32, 48, 64)
ANCHOR_WIDTH = 1 + 3 + len(DIRECTIONS) * (3 + 3 * (len(NEAR_STEPS) + len(FAR_STEPS)))
MULTISCALE_WIDTH = 2 * ANCHOR_WIDTH


def multiscale_support(world: Terrain | FlatGround, own: Vec3, opponent: Vec3 | None, *,
                       loaded: Callable[[int, int], bool] | None = None) -> tuple[float, ...]:
    """Sample known full-block columns in the observing client's loaded world.

    Center then eight clockwise world-aligned rays (starting north), for each
    anchor. Edges scan every step through 16; far points are sparse landmarks.
    Opponent coordinates must come from the receiver's interpolated view.
    """
    values = []
    for anchor in (own, opponent):
        if anchor is None:
            values.extend((0.,) * ANCHOR_WIDTH)
            continue
        bx, by, bz = map(floor, anchor)

        def column(x, z):
            if loaded is not None and not loaded(x, z):
                return 0., 0., 0.
            if isinstance(world, FlatGround):
                top = min(by + 4, ceil(world.height))
            else:
                top = max((min(by + 4, box.maximum[1]) for box in world.solids
                           if box.minimum[0] <= x < box.maximum[0]
                           and box.minimum[2] <= z < box.maximum[2]
                           and box.minimum[1] < by + 4), default=by - 8)
            return (1., 1., (top - by) / 8) if top > by - 8 else (1., 0., 0.)

        values.extend((1., *column(bx, bz)))
        for dx, dz in DIRECTIONS:
            def sample(step):
                stride = (181 * step + 128) // 256 if dx and dz else step
                return column(bx + dx * stride, bz + dz * stride)

            edge = (1., 0., 0.)  # horizon, confirmed drop, visibility stop
            points = []
            scanning = True
            for step in range(1, 17):
                keep = step in NEAR_STEPS
                if not keep and not scanning:
                    continue
                point = sample(step)
                if keep:
                    points.extend(point)
                if scanning and (not point[0] or not point[1] or point[2] < -.125):
                    edge = (step / 16, point[0], 1 - point[0])
                    scanning = False
            values.extend((*edge, *points))
            for step in FAR_STEPS:
                values.extend(sample(step))
    return tuple(values)
