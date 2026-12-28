"""Observation-only offline opponents for the disengagement and opening tests."""

from random import Random

from learning.curriculum_env import bearing
from physics._math import float32
from physics.duel import DuelAction
from physics.fixed_rule import has_pick
from physics.movement import MovementInput


def turn(current, error, limit):
    return float32(current + .15 * round(min(limit, max(-limit, error)) / .15))


def facing(observation, yaw_error, pitch_error):
    own = observation.own
    return (turn(own.yaw, (yaw_error + 180) % 360 - 180, 60),
            max(-90., min(90., turn(own.pitch, pitch_error, 30))))


class RetreatOpponent:
    """Trade briefly, then sprint out and choose a re-entry from the visible gap."""

    def __init__(self, seed, *, walk_ticks=0, can_return=True):
        self.walk_ticks = walk_ticks
        self.can_return = can_return
        self.rng = Random(seed)
        self.phase = "approach"
        self.age = 0
        self.trade_ticks = 0
        self.exit_angle = 0.
        self.previous_gap = None

    def enter(self, phase):
        self.phase, self.age = phase, 0

    def act(self, observation):
        _, _, _, gap, yaw_error, pitch_error = bearing(observation)
        closing = self.previous_gap is not None and self.previous_gap - gap > .09
        self.previous_gap = gap
        self.age += 1
        if self.phase in ("approach", "reentry") and gap <= 3.2:
            self.enter("trade")
            self.trade_ticks = self.rng.randint(5, 10)
        elif self.phase == "trade" and (self.age >= self.trade_ticks or (
                self.age >= 3 and observation.own.hurt_time >= 8)):
            self.enter("retreat")
            self.exit_angle = self.rng.choice((-1, 1)) * self.rng.uniform(12, 32)
            self.exit_gap = self.rng.uniform(5.6, 7.1)
            self.min_exit = self.rng.randint(13, 20)
            self.max_exit = self.min_exit + self.rng.randint(5, 10)
        elif self.phase == "retreat" and self.can_return and (self.age >= self.max_exit or (
                self.age >= self.min_exit and gap >= self.exit_gap and not closing)):
            self.enter("reentry")
        retreating = self.phase == "retreat"
        if retreating:
            yaw_error += 180 + self.exit_angle
            pitch_error = -observation.own.pitch
        yaw, pitch = facing(observation, yaw_error, pitch_error)
        aligned = abs((yaw_error + 180) % 360 - 180) <= 75
        tap = not retreating and has_pick(observation, yaw, pitch)
        walking = retreating and self.walk_ticks > 0 and self.age <= self.walk_ticks
        # Vanilla sprint can outlast release of the sprint key. One tick
        # without forward removes the sprint latch before the walk interval.
        forward = aligned and not (walking and self.age == 0)
        return DuelAction(MovementInput(forward=forward, sprint=not walking), yaw, pitch, int(tap))


class OpeningOpponent:
    """Time a single opening jump and aim to land a descending sword hit."""

    def __init__(self, seed, *, jump=True):
        self.jump_enabled = jump
        self.phase = "approach"
        self.airborne = False
        self.previous_gap = None
        self.lead = Random(seed).uniform(4.8, 6.3)

    def act(self, observation):
        _, _, _, gap, yaw_error, pitch_error = bearing(observation)
        own = observation.own
        yaw, pitch = facing(observation, yaw_error, pitch_error)
        closing = 0. if self.previous_gap is None else self.previous_gap - gap
        self.previous_gap = gap
        aligned = abs(yaw_error) <= 45
        jump = (self.jump_enabled and self.phase == "approach" and own.movement.on_ground
                and aligned and gap <= self.lead + min(1.4, max(0., closing) * 2))
        if jump:
            self.phase = "jump"
        if self.phase == "jump":
            self.airborne |= not own.movement.on_ground
            if self.airborne and own.movement.on_ground:
                self.phase = "trade"
        pick = has_pick(observation, yaw, pitch)
        descending = not own.movement.on_ground and own.movement.velocity[1] < -.04
        tap = pick and (not self.jump_enabled or self.phase == "trade" or (self.phase == "jump" and descending))
        if tap:
            self.phase = "trade"
        return DuelAction(MovementInput(forward=abs(yaw_error) <= 75, sprint=True, jump=jump),
                          yaw, pitch, int(tap))
