"""Scoped standing Survival player tracker and remote-player interpolation."""

import math
from dataclasses import dataclass, replace
from typing import Optional

from physics._math import Vec3, float32
from physics.damage import Weapon
from physics.duel import OpponentView, ServerState


PositionWire = tuple[int, int, int]
LookWire = tuple[int, int]


def position_wire(feet: Vec3) -> PositionWire:
    x, y, z = feet
    return math.floor(x * 32), math.floor(y * 32), math.floor(z * 32)


def position_from_wire(wire: PositionWire) -> Vec3:
    x, y, z = wire
    return x / 32, y / 32, z / 32


def angle_wire(angle: float) -> int:
    return math.floor(float32(float32(float32(angle) * 256) / 360))


def angle_from_wire(angle: int) -> float:
    return ((angle + 128) % 256 - 128) * (360 / 256)


@dataclass(frozen=True)
class RemotePose:
    coordinates: PositionWire
    look: Optional[LookWire]
    on_ground: bool
    absolute: bool = False


@dataclass(frozen=True)
class RemoteFlags:
    sprinting: bool
    blocking: bool
    weapon: Weapon
    sneaking: bool = False


@dataclass(frozen=True)
class RemoteHead:
    yaw: int


class PlayerTracker:
    def __init__(self, state: ServerState, *, phase: int = 0):
        self.position = position_wire(state.feet)
        self.look = angle_wire(state.yaw), angle_wire(state.pitch)
        self.head = angle_wire(state.yaw if state.head_yaw is None else state.head_yaw)
        self.ground = state.on_ground
        self.flags = self.flags_at(state)
        # Initialize an already tracked player, with no join/spawn packet in flight.
        self.age = 2 + phase
        self.since_absolute = 0

    @staticmethod
    def flags_at(state: ServerState) -> RemoteFlags:
        return RemoteFlags(state.sprinting, state.damage.blocking, state.visible_weapon or state.weapon,
                           state.sneaking)

    def tick(self, state: ServerState, *, metadata_dirty=False) -> tuple:
        age = self.age
        self.age += 1
        flags = self.flags_at(state)
        flags_changed = metadata_dirty or flags != self.flags
        if age % 2 and not (state.airborne_dirty or flags_changed):
            return ()
        self.since_absolute += 1
        pos = position_wire(state.feet)
        look = angle_wire(state.yaw), angle_wire(state.pitch)
        delta = tuple(a - b for a, b in zip(pos, self.position))
        moved = max(map(abs, delta)) >= 4 or age % 60 == 0
        turned = max(abs(a - b) for a, b in zip(look, self.look)) >= 4
        absolute = (not all(-128 <= offset < 128 for offset in delta)
                    or self.since_absolute > 400 or self.ground != state.on_ground)
        updates = []
        if absolute:
            updates.append(RemotePose(pos, look, state.on_ground, absolute=True))
            self.ground = state.on_ground
            self.since_absolute = 0
        elif moved or turned:
            updates.append(RemotePose(delta if moved else (0, 0, 0),
                                      look if turned else None, state.on_ground))
        # Vanilla updates the sender's delta base only on its moved threshold.
        # A sub-threshold S18 still resets the receiver's base.
        if moved:
            self.position = pos
        if turned:
            self.look = look
        if flags_changed:
            self.flags = flags
            updates.append(flags)
        head = angle_wire(state.yaw if state.head_yaw is None else state.head_yaw)
        if abs(head - self.head) >= 4:
            self.head = head
            updates.append(RemoteHead(head))
        return tuple(updates)


class RemotePlayer:
    def __init__(self, state: ServerState):
        self.wire = position_wire(state.feet)
        flags = PlayerTracker.flags_at(state)
        self.view = OpponentView(
            position_from_wire(self.wire), angle_from_wire(angle_wire(state.yaw)),
            angle_from_wire(angle_wire(state.pitch)), state.on_ground, flags.sprinting,
            flags.weapon, flags.blocking, state.damage.hurt_time,
            angle_from_wire(angle_wire(state.yaw if state.head_yaw is None else state.head_yaw)),
            armor=state.armor, sneaking=flags.sneaking,
        )
        self._target = self.view.feet, self.view.yaw, self.view.pitch
        self._remaining = 0
        self._blocking = flags.blocking

    def apply_pose(self, packet: RemotePose) -> None:
        self.wire = (packet.coordinates if packet.absolute
                     else tuple(a + b for a, b in zip(self.wire, packet.coordinates)))
        feet = position_from_wire(self.wire)
        if packet.absolute and all(abs(a - b) < limit for a, b, limit in
                                   zip(self.view.feet, feet, (1 / 32, 1 / 64, 1 / 32))):
            feet = self.view.feet
        yaw, pitch = ((self.view.yaw, self.view.pitch) if packet.look is None
                      else tuple(map(angle_from_wire, packet.look)))
        self._target = feet, yaw, pitch
        self._remaining = 3
        self.view = replace(self.view, on_ground=packet.on_ground)

    def apply_flags(self, packet: RemoteFlags) -> None:
        self._blocking = packet.blocking
        self.view = replace(self.view, sprinting=packet.sprinting, weapon=packet.weapon,
                            sneaking=packet.sneaking)

    def apply_head(self, packet: RemoteHead) -> None:
        self.view = replace(self.view, head_yaw=angle_from_wire(packet.yaw))

    def hurt(self, ticks: int) -> None:
        self.view = replace(self.view, hurt_time=ticks)

    def tick(self) -> None:
        if self._remaining:
            v = self.view
            feet, yaw, pitch = self._target
            n = self._remaining
            yaw_delta = (yaw - v.yaw + 180) % 360 - 180
            self.view = replace(v, feet=tuple(a + (b - a) / n for a, b in zip(v.feet, feet)),
                                yaw=float32(math.fmod(float32(v.yaw + yaw_delta / n), 360)),
                                pitch=float32(math.fmod(float32(v.pitch + (pitch - v.pitch) / n), 360)))
            self._remaining -= 1
        if self.view.hurt_time or self.view.blocking != self._blocking:
            self.view = replace(self.view, blocking=self._blocking, hurt_time=max(0, self.view.hurt_time - 1))
