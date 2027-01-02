"""Immutable full-block terrain for controlled Bedwars arenas."""

from dataclasses import dataclass
from math import floor, isfinite

from physics._math import Vec3
from physics.geometry import Bounds, player_bounds
from physics.movement import CollisionResult


@dataclass(frozen=True)
class Platform:
    """Half-open horizontal footprint. The floor layer occupies [height-1, height)."""

    x_min: int
    z_min: int
    x_max: int
    z_max: int

    def __post_init__(self):
        if (any(type(v) is not int or abs(v) > 30_000_000
                for v in (self.x_min, self.z_min, self.x_max, self.z_max))
                or self.x_min >= self.x_max or self.z_min >= self.z_max):
            raise ValueError("platform requires nonempty integral X and Z ranges")

    def contains(self, x: int, z: int) -> bool:
        return self.x_min <= x < self.x_max and self.z_min <= z < self.z_max


@dataclass(frozen=True)
class BlockVolume:
    """Half-open rectangle of full blocks. No partial shapes or mutable blocks."""

    minimum: tuple[int, int, int]
    maximum: tuple[int, int, int]

    def __post_init__(self):
        for name in ("minimum", "maximum"):
            object.__setattr__(self, name, tuple(getattr(self, name)))
        if (len(self.minimum) != 3 or len(self.maximum) != 3
                or any(type(v) is not int or abs(v) > 30_000_000 for v in (*self.minimum, *self.maximum))
                or any(a >= b for a,b in zip(self.minimum, self.maximum))):
            raise ValueError("expected nonempty integral XYZ bounds")


def offset(box: Bounds, delta: Vec3) -> Bounds:
    return Bounds(tuple(a+b for a, b in zip(box.minimum, delta, strict=True)),
                  tuple(a+b for a, b in zip(box.maximum, delta, strict=True)))


def clipped(box: Bounds, solids: tuple[Bounds, ...], axis: int, delta: float) -> float:
    """AxisAlignedBB.calculate{Y,X,Z}Offset, with strict cross-axis overlap."""
    for block in solids:
        if not all(box.maximum[i] > block.minimum[i] and box.minimum[i] < block.maximum[i]
                   for i in range(3) if i != axis):
            continue
        if delta > 0 and box.maximum[axis] <= block.minimum[axis]:
            delta = min(delta, block.minimum[axis] - box.maximum[axis])
        elif delta < 0 and box.minimum[axis] >= block.maximum[axis]:
            delta = max(delta, block.maximum[axis] - box.minimum[axis])
    return delta


@dataclass(frozen=True)
class Terrain:
    height: int = 4
    platforms: tuple[Platform, ...] = ()
    slipperiness: float = .6
    void_y: float = -64.
    blocks: tuple[BlockVolume, ...] = ()

    def __post_init__(self):
        if (type(self.height) is not int or abs(self.height) > 30_000_000
                or not isfinite(self.void_y) or not -30_000_000 <= self.void_y < self.height - 1
                or not 0 < self.slipperiness <= 1):
            raise ValueError("invalid terrain height, slipperiness or void plane")
        tiles = tuple(self.platforms)
        blocks = tuple(self.blocks)
        if not all(isinstance(p, Platform) for p in tiles):
            raise ValueError("terrain requires Platform footprints")
        object.__setattr__(self, "platforms", tiles)
        if not all(isinstance(b, BlockVolume) for b in blocks):
            raise ValueError("terrain requires full-block volumes")
        object.__setattr__(self, "blocks", blocks)
        object.__setattr__(self, "_solids", tuple(
            Bounds((p.x_min, self.height-1, p.z_min), (p.x_max, self.height, p.z_max)) for p in tiles)
            + tuple(Bounds(b.minimum, b.maximum) for b in blocks))

    @property
    def solids(self):
        return self._solids

    def solid_cell(self, x: int, y: int, z: int) -> bool:
        return any(b.minimum[0] <= x < b.maximum[0] and b.minimum[1] <= y < b.maximum[1]
                   and b.minimum[2] <= z < b.maximum[2] for b in self.solids)

    def slipperiness_at(self, position: Vec3) -> float:
        x, y, z = map(floor, position)
        return self.slipperiness if self.solid_cell(x, y-1, z) else .6

    def admits_spawn(self, feet: Vec3) -> bool:
        return feet[1] >= self.void_y and not any(player_bounds(feet).intersects(solid) for solid in self._solids)

    def move(self, position: Vec3, displacement: Vec3, *, edge_sneak: bool = False) -> CollisionResult:
        x, y, z = position
        dx, dy, dz = displacement
        box = player_bounds(position)
        if edge_sneak and self._solids:
            dx, dz = self._sneak(box, dx, dz)
        elif edge_sneak:
            dx = dz = 0.

        my = clipped(box, self._solids, 1, dy)
        box = offset(box, (0., my, 0.))
        mx = clipped(box, self._solids, 0, dx)
        box = offset(box, (mx, 0., 0.))
        mz = clipped(box, self._solids, 2, dz)
        return CollisionResult((x+mx, y+my, z+mz), mx != dx, my != dy, mz != dz)

    def _sneak(self, box: Bounds, x: float, z: float) -> tuple[float, float]:
        def supported(dx, dz):
            below = offset(box, (dx, -1., dz))
            return any(below.intersects(solid) for solid in self._solids)

        def reduce(value):
            return 0. if abs(value) < .05 else value - .05 if value > 0. else value + .05

        while x and not supported(x, 0.):
            x = reduce(x)
        while z and not supported(0., z):
            z = reduce(z)
        while x and z and not supported(x, z):
            x, z = reduce(x), reduce(z)
        return x, z


def bridge_arena(*, height=4, width=1, length=8, room=5, void_y=-64.) -> Terrain:
    """Two square rooms along Z connected by a centered bridge of the given width."""
    if any(type(v) is not int or v <= 0 for v in (width, length, room)) or width > room:
        raise ValueError("expected positive room, bridge length, and width no larger than the room")
    left = -(room//2)
    bridge_left = -(width//2)
    return Terrain(height, (Platform(left, -room, left+room, 0),
                            Platform(bridge_left, 0, bridge_left+width, length),
                            Platform(left, length, left+room, length+room)), void_y=void_y)


def elongated_platform(*, width=12, length=60, height=64, fall_depth=2.,
                       distance=20., edge_margins=(6., 6.), reflected=False, rotated=False):
    """Prepare a flat elevated course with independently placed edge starts.

    The arena adjudicates a fall below its configured plane. It retains
    ordinary Minecraft movement, sneaking, and collision above that plane.
    """
    if (type(width) is not int or type(length) is not int or width < 2 or length < 4
            or not isfinite(fall_depth) or fall_depth <= 1
            or not isfinite(distance) or not 0 < distance < length-1
            or len(edge_margins) != 2
            or any(not isfinite(m) or not .3 <= m <= width/2 for m in edge_margins)):
        raise ValueError("invalid platform size, fall plane, spawn distance or edge margins")
    left, near = -(width//2), -(length//2)
    center = near+length/2
    cross = tuple(left+width-m if reflected else left+m for m in edge_margins)
    spawns = ((cross[0],float(height),center-distance/2),(cross[1],float(height),center+distance/2))
    footprint = Platform(left,near,left+width,near+length)
    if rotated:
        footprint = Platform(near,left,near+length,left+width)
        spawns = tuple((z,y,x) for x,y,z in spawns)
    return Terrain(height,(footprint,),void_y=height-fall_depth), spawns
