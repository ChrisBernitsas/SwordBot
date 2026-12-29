"""Opt-in causal client signals for experimental observations."""

from dataclasses import dataclass

from physics._math import Vec3, float32


@dataclass
class ArmAnimation:
    """Unenchanted, no-potion 1.8.9 player arm animation."""

    frame: int | None = None

    def swing(self):
        if self.frame is None or self.frame < 0 or self.frame >= 3:
            self.frame = -1
            return True
        return False

    def tick(self):
        if self.frame is not None:
            self.frame = self.frame + 1 if self.frame < 5 else None


@dataclass(frozen=True)
class RemoteSwing:
    """S0B animation type 0 for the already tracked opponent."""


@dataclass(frozen=True)
class Feedback:
    time_ns: int
    fall_distance: float | None
    swing_frame: int | None
    swing_total: int
    swing_at: int | None
    damage_total: float
    damage_at: int | None
    velocity: Vec3
    velocity_total: int
    velocity_at: int | None
    pose_at: int | None


class ClientFeedback:
    def __init__(self, grounded):
        self.time = 0
        self.fall = 0. if grounded else None
        self.swing = ArmAnimation()
        self.swing_total, self.swing_at = 0, None
        self.damage_total, self.damage_at = 0., None
        self.velocity, self.velocity_total, self.velocity_at = (0., 0., 0.), 0, None
        self.pose_at = None

    def receive_swing(self, stamp):
        self.swing.swing()
        self.swing_total += 1
        self.swing_at = stamp

    def receive_health(self, previous, current, stamp):
        if current < previous:
            self.damage_total += previous - current
            self.damage_at = stamp

    def receive_velocity(self, vector, stamp):
        self.velocity = vector
        self.velocity_total += 1
        self.velocity_at = stamp

    def update_movement(self, before, after):
        if after.on_ground:
            self.fall = 0.
        elif self.fall is not None:
            self.fall = float32(self.fall + max(0., before.position[1] - after.position[1]))

    def sample(self):
        return Feedback(self.time, self.fall, self.swing.frame, self.swing_total, self.swing_at,
                        self.damage_total, self.damage_at, self.velocity, self.velocity_total,
                        self.velocity_at, self.pose_at)
