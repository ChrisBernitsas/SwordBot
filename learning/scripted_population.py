"""Configurable observation-only sparring opponents for the offline curriculum."""

from collections import deque
from dataclasses import dataclass
from math import atan2, degrees, hypot
from random import Random

from physics._math import float32
from physics.damage import Weapon
from physics.duel import DuelAction
from physics.fixed_rule import has_pick
from physics.item_use import RightClick
from physics.movement import MovementInput


@dataclass(frozen=True)
class SparringStyle:
    reaction_ticks: int = 0
    yaw_limit: float = 36
    pitch_limit: float = 24
    aim_noise: float = 0.
    tap_interval: int = 2
    hurt_gate: int = 10
    sprint: bool = True
    strafe_ticks: int = 0
    strafe_range: float = 3.8
    spacing: tuple[float, float] | None = None
    sprint_reset: int = 0
    jump_reset: bool = False
    critical_opening: float = 0.
    sprint_jump_range: float = 0.
    retreat_ticks: int = 0
    retreat_cooldown: int = 30
    block_ticks: int = 0

    def __post_init__(self):
        durations = (self.reaction_ticks, self.strafe_ticks, self.sprint_reset, self.retreat_ticks,
                     self.retreat_cooldown, self.block_ticks)
        if any(type(value) is not int or value < 0 for value in durations) or self.tap_interval < 1:
            raise ValueError("sparring controls require nonnegative whole ticks and a positive tap interval")
        if self.spacing is not None and not 0 < self.spacing[0] < self.spacing[1]:
            raise ValueError("spacing requires an ordered, positive distance band")


TRAIN_STYLES = {
    "Rush": SparringStyle(reaction_ticks=2, yaw_limit=27, aim_noise=.10, sprint_jump_range=5.3),
    "Reset": SparringStyle(strafe_ticks=11, sprint_reset=1, jump_reset=True, hurt_gate=3),
    "Critical": SparringStyle(critical_opening=5.4, strafe_ticks=13, tap_interval=3),
    "Reentry": SparringStyle(reaction_ticks=2, strafe_ticks=13, retreat_ticks=13, retreat_cooldown=24),
    "Spacing": SparringStyle(reaction_ticks=1, spacing=(2.25, 2.85), strafe_ticks=9, sprint_reset=1),
    "BlockTrade": SparringStyle(block_ticks=3, jump_reset=True, yaw_limit=30, tap_interval=3),
}

HOLDOUT_STYLES = {
    "ResetSpacing": SparringStyle(reaction_ticks=3, yaw_limit=30, aim_noise=.06, spacing=(2.05, 2.8),
                                  strafe_ticks=7, sprint_reset=2, jump_reset=True, hurt_gate=5),
    "CriticalReentry": SparringStyle(reaction_ticks=1, critical_opening=6., retreat_ticks=16,
                                    retreat_cooldown=20, strafe_ticks=9, block_ticks=2),
    "JumpBlockRush": SparringStyle(yaw_limit=42, pitch_limit=18, sprint_jump_range=5.7, block_ticks=4,
                                  strafe_ticks=15, sprint_reset=1),
}


PILOT_STYLES = {
    "WideCounter": SparringStyle(reaction_ticks=2, yaw_limit=31, spacing=(2.6, 3.25),
                                 strafe_ticks=6, sprint_reset=2, block_ticks=2),
    "AirReentry": SparringStyle(critical_opening=6.1, sprint_jump_range=7.2, retreat_ticks=11,
                                retreat_cooldown=18, strafe_ticks=12, tap_interval=4),
    "PatientBlock": SparringStyle(reaction_ticks=3, yaw_limit=34, aim_noise=.07, hurt_gate=2,
                                   spacing=(2.15, 2.7), jump_reset=True, block_ticks=5),
}


def wrap(degrees_):
    return (degrees_ + 180) % 360 - 180


def turn(angle, error, maximum):
    steps = int(maximum / .15)
    return float32(angle + .15 * min(steps, max(-steps, round(error / .15))))


class SparringOpponent:
    def __init__(self, style, seed):
        self.style = style
        self.seen = deque(maxlen=style.reaction_ticks + 1)
        self.rng = Random(seed)
        self.tick = 0
        self.next_tap = 0
        self.reset_until = self.block_until = self.retreat_until = self.retreat_ready = 0
        self.opening = "ready" if style.critical_opening else "done"
        self.previous_hurt = 0
        self.strafe_right = bool(self.rng.getrandbits(1))

    def act(self, obs):
        own, other, style = obs.own, obs.opponent, self.style
        self.tick += 1
        self.seen.append(other.feet)
        x, y, z = own.movement.position
        tx, ty, tz = self.seen[0]
        gap = hypot(tx - x, tz - z)
        eye = y + own.movement.eye_height
        height = min(max(eye, ty + .4), ty + 1.5)
        if style.aim_noise:
            tx, height, tz = (p + self.rng.gauss(0, style.aim_noise) for p in (tx, height, tz))
        toward = degrees(atan2(x - tx, tz - z))
        retreat = self.tick < self.retreat_until
        heading = toward + 180 if retreat else toward
        error = wrap(heading - own.yaw)
        yaw = turn(own.yaw, error, style.yaw_limit)
        pitch_target = 0. if retreat else -degrees(atan2(height - eye, hypot(tx - x, tz - z)))
        pitch = max(-90., min(90., turn(own.pitch, pitch_target - own.pitch, style.pitch_limit)))
        aligned = abs(wrap(heading - yaw)) <= 65

        grounded = own.movement.on_ground
        jump_ready = grounded and own.movement.jump_ticks <= 1
        if self.opening == "ascending" and not grounded:
            self.opening = "airborne"
        if self.opening == "airborne" and grounded:
            self.opening = "done"
        opening_jump = (self.opening == "ready" and jump_ready and aligned and not retreat
                        and gap <= style.critical_opening)
        if opening_jump:
            self.opening = "ascending"
        descending = not grounded and own.movement.velocity[1] < -.04
        opening_allows_tap = self.opening in ("ready", "done") or (self.opening == "airborne" and descending)

        already_using = own.blocking
        hold_block = already_using and self.tick < self.block_until and not retreat
        tap = (not retreat and not already_using and opening_allows_tap and self.tick >= self.next_tap
               and other.hurt_time <= style.hurt_gate and has_pick(obs, yaw, pitch))
        start_block = tap and style.block_ticks > 0 and own.weapon is not Weapon.EMPTY_HAND
        if tap:
            if self.opening != "done" and not opening_jump:
                self.opening = "done"
            self.next_tap = self.tick + style.tap_interval
            self.reset_until = self.tick + style.sprint_reset
            if start_block:
                self.block_until = self.tick + style.block_ticks
            if style.retreat_ticks and self.tick >= self.retreat_ready:
                # Begin on the following decision. This tick uses the attack ray.
                self.retreat_until = self.tick + 1 + style.retreat_ticks
                self.retreat_ready = self.retreat_until + style.retreat_cooldown

        forward, back = aligned, False
        if style.spacing and not retreat and not opening_jump and self.opening != "airborne":
            low, high = style.spacing
            forward, back = aligned and gap > high, aligned and gap < low
        if self.tick < self.reset_until:
            forward = back = False
        sprint = style.sprint and forward and not (hold_block or start_block)
        jump_reset = style.jump_reset and own.hurt_time >= 8 and own.hurt_time > self.previous_hurt
        self.previous_hurt = own.hurt_time
        sprint_jump = sprint and style.sprint_jump_range > 0 and gap >= style.sprint_jump_range and not retreat
        jump = jump_ready and (opening_jump or jump_reset or sprint_jump)

        if style.strafe_ticks and self.tick % style.strafe_ticks == 0:
            self.strafe_right = not self.strafe_right
        strafe = style.strafe_ticks > 0 and not retreat and gap <= style.strafe_range
        return DuelAction(MovementInput(forward=forward, back=back, left=strafe and not self.strafe_right,
                                       right=strafe and self.strafe_right, jump=jump, sprint=sprint),
                          yaw=yaw, pitch=pitch, attack_presses=int(tap),
                          right_click=RightClick(int(start_block), hold_block or start_block))
