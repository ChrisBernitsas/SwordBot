"""One local Survival player movement tick on a loaded, dry surface."""

import math
from dataclasses import dataclass, replace
from typing import Optional, Protocol, Tuple

from physics._math import Vec3, float32, sin_cos, travel_radians
from physics.knockback import WireVelocity, decode_velocity_packet

_STANDING_EYE = float32(1.62)
_SNEAKING_EYE = float32(_STANDING_EYE - float32(0.08))


@dataclass(frozen=True)
class ClientMovement:
    """Local position and motion at a tick boundary, in blocks and blocks/tick."""

    position: Vec3
    velocity: Vec3
    on_ground: bool
    jump_ticks: int = 0
    sprint_ticks: int = 0
    horizontal_collision: bool = False
    air_sprinting: Optional[bool] = None
    sneaking: bool = False
    sprint_flag: Optional[bool] = None
    sprint_speed: Optional[bool] = None

    @property
    def eye_height(self) -> float:
        return _SNEAKING_EYE if self.sneaking else _STANDING_EYE

    @property
    def sprinting(self) -> bool:
        return self.sprint_ticks > 0 if self.sprint_flag is None else self.sprint_flag


@dataclass(frozen=True)
class MovementInput:
    forward: bool = False
    back: bool = False
    left: bool = False
    right: bool = False
    jump: bool = False
    sprint: bool = False
    sneak: bool = False


@dataclass(frozen=True)
class MovementTuning:
    walk_speed: float = 0.1
    air_acceleration: float = 0.02


@dataclass(frozen=True)
class CollisionResult:
    position: Vec3
    clipped_x: bool = False
    clipped_y: bool = False
    clipped_z: bool = False


class MovementWorld(Protocol):
    def slipperiness_at(self, position: Vec3) -> float:
        ...

    def move(self, position: Vec3, displacement: Vec3, *, edge_sneak: bool = False) -> CollisionResult:
        ...


@dataclass(frozen=True)
class FlatGround:
    height: float
    slipperiness: float = 0.6

    def slipperiness_at(self, position: Vec3) -> float:
        return self.slipperiness

    def move(self, position: Vec3, displacement: Vec3, *, edge_sneak: bool = False) -> CollisionResult:
        x, y, z = position
        dx, dy, dz = displacement
        if y < self.height:
            raise ValueError("player feet start below the flat ground")
        clipped_y = dy < self.height - y
        return CollisionResult((x + dx, self.height if clipped_y else y + dy, z + dz),
                               clipped_y=clipped_y)


def apply_velocity_packet(state: ClientMovement, packet: WireVelocity) -> ClientMovement:
    """Apply an S12 velocity assignment before the next local movement tick."""
    return replace(state, velocity=decode_velocity_packet(packet))


def _travel_acceleration(strafe: float, forward: float, speed: float, yaw: float) -> Tuple[float, float]:
    squared = float32(float32(strafe * strafe) + float32(forward * forward))
    if squared < float32(1e-4):
        return 0.0, 0.0
    scale = float32(speed / max(1.0, float32(math.sqrt(squared))))
    strafe, forward = float32(strafe * scale), float32(forward * scale)
    sine, cosine = sin_cos(travel_radians(yaw))
    return (
        float32(float32(strafe * cosine) - float32(forward * sine)),
        float32(float32(forward * cosine) + float32(strafe * sine)),
    )


def jump_motion(velocity: Vec3, *, yaw: float, sprinting: bool) -> Vec3:
    """Apply the shared living-entity jump impulse before any travel."""
    vx, _, vz = velocity
    if sprinting:
        sine, cosine = sin_cos(float32(float32(yaw) * float32(0.017453292)))
        vx -= float32(sine * float32(0.2))
        vz += float32(cosine * float32(0.2))
    return vx, float32(0.42), vz


def step_movement(
    state: ClientMovement,
    controls: MovementInput,
    world: MovementWorld,
    *,
    yaw: float,
    tuning: MovementTuning = MovementTuning(),
    using_item: bool = False,
    sprint_override: Optional[bool] = None,
) -> ClientMovement:
    """Advance through input, jump, acceleration, collision, then gravity and drag.

    Active item use slows the client axes and prevents local sprint. An explicit
    sprint override lets the server shadow step use its authoritative sprint flag.
    """
    forward = int(controls.forward) - int(controls.back)
    strafe = int(controls.left) - int(controls.right)
    sprint_ticks = max(0, state.sprint_ticks - 1)
    sprinting = state.sprinting
    speed_flag = sprinting if state.sprint_speed is None else state.sprint_speed
    if sprint_override is not None:
        sprinting = speed_flag = sprint_override
        sprint_ticks = int(sprinting)
    else:
        if state.sprint_ticks == 1:
            sprinting = speed_flag = False
        can_sprint = forward >= 1 and not (state.horizontal_collision or using_item or controls.sneak)
        if sprinting and not can_sprint:
            sprinting = speed_flag = False
            sprint_ticks = 0
        elif not sprinting and can_sprint and controls.sprint:
            sprinting = speed_flag = True
            sprint_ticks = 600

    vx, vy, vz = (v if abs(v) >= 0.005 else 0.0 for v in state.velocity)
    jump_ticks = max(0, state.jump_ticks - 1) if controls.jump else 0
    if controls.jump and state.on_ground and jump_ticks == 0:
        vx, vy, vz = jump_motion((vx, vy, vz), yaw=yaw, sprinting=sprinting)
        jump_ticks = 10

    friction = float32(0.91)
    if state.on_ground:
        friction = float32(float32(world.slipperiness_at(state.position)) * friction)
        scale = float32(float32(0.16277136) / float32(float32(friction * friction) * friction))
        walk = float32(tuning.walk_speed)
        if speed_flag:
            walk = float32(walk * (1.0 + float32(0.3)))
        speed = float32(walk * scale)
    else:
        # EntityPlayer sets jumpMovementFactor at the end of the previous tick.
        air = float32(tuning.air_acceleration)
        air_sprinting = state.sprinting if state.air_sprinting is None else state.air_sprinting
        speed = float32(air + air * 0.3) if air_sprinting else air

    input_scale = float32(0.3) if controls.sneak else 1.0
    if using_item:
        input_scale = float32(input_scale * float32(0.2))
    ax, az = _travel_acceleration(float32(strafe * input_scale * float32(0.98)),
                                  float32(forward * input_scale * float32(0.98)), speed, yaw)
    vx += ax
    vz += az
    moved = world.move(state.position, (vx, vy, vz), edge_sneak=controls.sneak and state.on_ground)
    on_ground = moved.clipped_y and vy < 0.0
    vx = 0.0 if moved.clipped_x else vx
    vy = 0.0 if moved.clipped_y else vy
    vz = 0.0 if moved.clipped_z else vz
    return ClientMovement(moved.position,
                          (vx * friction, (vy - 0.08) * float32(0.98), vz * friction),
                          on_ground, jump_ticks, sprint_ticks, moved.clipped_x or moved.clipped_z,
                          sneaking=controls.sneak,
                          sprint_flag=sprinting if sprinting != (sprint_ticks > 0) else None,
                          sprint_speed=speed_flag if speed_flag != sprinting else None)
