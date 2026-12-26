"""Client picking for one visible opponent over an ordinary flat Minecraft 1.8.9 floor."""

import math
from dataclasses import dataclass
from enum import Enum
from typing import Optional

from physics._math import Vec3, float32, sin_cos

_SURVIVAL_BLOCK_REACH = 4.5
_SURVIVAL_ENTITY_REACH = 3.0
_COLLISION_BORDER = float32(0.1)
_MIN_PLANE_DELTA_SQUARED = 1.0000000116860974e-7


def squared_distance(first: Vec3, second: Vec3) -> float:
    x, y, z = (a - b for a, b in zip(first, second))
    return x * x + y * y + z * z


@dataclass(frozen=True)
class Bounds:
    minimum: Vec3
    maximum: Vec3

    def contains(self, point: Vec3) -> bool:
        return all(low < value < high for low, value, high in zip(self.minimum, point, self.maximum))

    def expanded(self, margin: float) -> "Bounds":
        x, y, z = self.minimum
        u, v, w = self.maximum
        return Bounds((x - margin, y - margin, z - margin), (u + margin, v + margin, w + margin))


def player_bounds(feet: Vec3, *, width: float = 0.6, height: float = 1.8) -> Bounds:
    """Player box at its current client feet position."""
    x, y, z = feet
    radius = float32(width) / 2.0
    return Bounds((x - radius, y, z - radius), (x + radius, y + float32(height), z + radius))


@dataclass(frozen=True)
class ClientView:
    feet: Vec3
    head_yaw: float
    pitch: float
    eye_height: float = 1.62

    @property
    def eyes(self) -> Vec3:
        x, y, z = self.feet
        return x, y + float32(self.eye_height), z


def look_vector(head_yaw: float, pitch: float) -> Vec3:
    """Convert living-entity look angles in degrees using vanilla float trig."""
    radians = float32(0.017453292)
    yaw_arg = float32(float32(-float32(head_yaw) * radians) - float32(math.pi))
    pitch_arg = float32(-float32(pitch) * radians)
    yaw_sin, yaw_cos = sin_cos(yaw_arg)
    pitch_sin, pitch_cos = sin_cos(pitch_arg)
    return float32(yaw_sin * -pitch_cos), pitch_sin, float32(yaw_cos * -pitch_cos)


def intersect_segment(bounds: Bounds, start: Vec3, end: Vec3) -> Optional[Vec3]:
    """First box face on a closed segment, including exit faces from inside."""
    delta = tuple(b - a for a, b in zip(start, end))
    closest = None
    closest_squared = math.inf
    for axis, component in enumerate(delta):
        if component * component < _MIN_PLANE_DELTA_SQUARED:
            continue
        for plane in (bounds.minimum[axis], bounds.maximum[axis]):
            fraction = (plane - start[axis]) / component
            if not 0.0 <= fraction <= 1.0:
                continue
            x, y, z = (a + d * fraction for a, d in zip(start, delta))
            point = (x, y, z)
            if any(not bounds.minimum[i] <= point[i] <= bounds.maximum[i]
                   for i in range(3) if i != axis):
                continue
            distance_squared = squared_distance(start, point)
            if distance_squared < closest_squared:
                closest, closest_squared = point, distance_squared
    return closest


class PickKind(Enum):
    MISS = "miss"
    BLOCK = "block"
    ENTITY = "entity"


@dataclass(frozen=True)
class MouseOver:
    kind: PickKind
    point: Optional[Vec3] = None
    target_id: Optional[int] = None


@dataclass(frozen=True)
class ClientTarget:
    entity_id: int
    bounds: Bounds
    pickable: bool = True


def _trace_flat_floor(start: Vec3, end: Vec3, floor_height: Optional[int]) -> MouseOver:
    """Walk unit cells over a level floor and keep the last air MISS."""
    end_cell = tuple(map(math.floor, end))
    cell = tuple(map(math.floor, start))
    cursor = start
    result = MouseOver(PickKind.MISS)
    # X loses ties against Y, and both lose ties against Z in World.rayTraceBlocks.
    for _ in range(201):
        if cell == end_cell:
            break
        remaining = tuple(b - a for a, b in zip(cursor, end))
        crossings = []
        for axis, (current, destination) in enumerate(zip(cell, end_cell)):
            if current == destination:
                continue
            positive = destination > current
            plane = current + int(positive)
            fraction = (plane - cursor[axis]) / remaining[axis]
            crossings.append((fraction if fraction else -0.0001, -axis, plane, positive))
        fraction, negative_axis, plane, positive = min(crossings)
        axis = -negative_axis
        cursor = tuple(float(plane) if i == axis else a + d * fraction
                       for i, (a, d) in enumerate(zip(cursor, remaining)))
        cell = tuple(math.floor(value) - int(i == axis and not positive)
                     for i, value in enumerate(cursor))
        if floor_height is not None and cell[1] < floor_height:
            x, y, z = cell
            local_start = (cursor[0] - x, cursor[1] - y, cursor[2] - z)
            local_end = (end[0] - x, end[1] - y, end[2] - z)
            face = intersect_segment(Bounds((0, 0, 0), (1, 1, 1)), local_start, local_end)
            if face is not None:
                return MouseOver(PickKind.BLOCK, (face[0] + x, face[1] + y, face[2] + z))
        else:
            result = MouseOver(PickKind.MISS, cursor)
    return result


def pick_player(
    view: ClientView,
    target: Optional[ClientTarget],
    *,
    floor_height: Optional[int] = None,
) -> MouseOver:
    """Pick the opponent from a single client snapshot in Survival."""
    eyes = view.eyes
    x, y, z = (eye + axis * _SURVIVAL_BLOCK_REACH
               for eye, axis in zip(eyes, look_vector(view.head_yaw, view.pitch)))
    end = (x, y, z)
    block = _trace_flat_floor(eyes, end, floor_height)
    if target is None or not target.pickable:
        return block

    bounds = target.bounds.expanded(_COLLISION_BORDER)
    intercept = intersect_segment(bounds, eyes, end)
    starts_inside = bounds.contains(eyes)
    if intercept is None and not starts_inside:
        return block

    point = intercept if intercept is not None else eyes
    distance = math.sqrt(squared_distance(eyes, point))
    selection_distance = 0.0 if starts_inside else distance
    limit = (math.sqrt(squared_distance(eyes, block.point))
             if block.point is not None else _SURVIVAL_BLOCK_REACH)
    if not starts_inside and selection_distance >= limit:
        return block
    if distance > _SURVIVAL_ENTITY_REACH:
        return MouseOver(PickKind.MISS, point)
    if block.point is not None and selection_distance >= limit:
        return block
    return MouseOver(PickKind.ENTITY, point, target.entity_id)
