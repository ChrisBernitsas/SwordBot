"""Observation-only turn, run, jump, counterattack and exit cycle."""

from dataclasses import dataclass
from random import Random

from learning.curriculum_env import bearing
from learning.human_reentry import turn, wrap
from physics.duel import DuelAction
from physics.fixed_rule import has_pick
from physics.item_use import RightClick
from physics.movement import MovementInput


@dataclass(frozen=True)
class CycleParameters:
    exit_gap: float = 7.
    jump_gap: float = 6.4
    lead: float = 3.
    coast_at: float = 3.6
    block_at: float = 3.3
    descent: float = .035
    block: str = "both"
    attempts: int = 1
    cadence: int = 2
    back_delay: int = 1
    turn_delay: int = 4
    sprint: str = "release"
    fallback: bool = False


class ReentryCycle:
    def __init__(self, seed, params=CycleParameters()):
        self.p = params
        self.phase = "exit"
        self.side = Random(seed).choice((-1, 1))
        self.age = self.tick = self.taps = 0
        self.gap = None
        self.closure = 0.
        self.last_attack = -100
        self.airborne = False

    def enter(self, phase):
        self.phase, self.age = phase, 0
        if phase == "approach":
            self.taps, self.airborne = 0, False
        if phase == "exit":
            self.side *= -1

    def act(self, obs, click_available=True):
        p, own = self.p, obs.own
        _, _, _, gap, yaw, pitch = bearing(obs)
        self.tick += 1
        self.age += 1
        if self.gap is not None:
            self.closure = .5*self.closure + .5*(self.gap-gap)
        self.gap = gap
        ground = own.movement.on_ground
        vy = own.movement.velocity[1]
        if self.phase == "exit" and (gap >= p.exit_gap or self.age >= 40):
            self.enter("approach")

        forward = back = jump = attack = use = False
        sprint = True
        if self.phase == "exit":
            yaw, pitch = wrap(yaw+180+self.side*5), -own.pitch
            forward = abs(yaw) <= 90
            back = not forward
        elif self.phase == "recover":
            back = self.age >= p.back_delay
            sprint = p.sprint == "hold"
            use = p.block in ("after", "both") and gap <= p.block_at+.4
        else:
            forward = abs(yaw) <= 60 and gap + min(0., -self.closure) > p.coast_at
            sprint = p.sprint == "hold" or forward
            launch = p.jump_gap + p.lead*(self.closure-.35)
            if (self.phase == "approach" and ground and own.movement.jump_ticks <= 1
                    and p.coast_at < gap <= launch and abs(yaw) <= 32):
                jump = True
                self.enter("jump")
            self.airborne |= not ground
            descending = not ground and vy <= -p.descent
            attack = descending or p.fallback and ground and not jump and gap < 3.15
            use = (p.block in ("before", "both") and gap <= p.block_at
                   and not descending and not self.taps and self.phase != "recover")
            if self.airborne and ground and not p.fallback or self.age >= 24:
                self.enter("recover")

        new_yaw, new_pitch = turn(own.yaw, own.pitch, yaw, pitch, 180)
        # A release consumes the current use-state tick. A subsequent pick can attack.
        if (attack and click_available and self.taps < p.attempts and not own.blocking
                and self.tick-self.last_attack >= p.cadence and has_pick(obs, new_yaw, new_pitch)):
            self.last_attack = self.tick
            self.taps += 1
            if p.sprint == "reset":
                sprint = forward = False
            use = p.block in ("after", "both") and self.taps == p.attempts
            if self.taps == p.attempts:
                self.enter("recover")
        if self.phase == "recover" and self.age >= p.turn_delay:
            self.enter("exit")
            use = False
        return DuelAction(MovementInput(forward=forward, back=back, jump=jump, sprint=sprint),
                          new_yaw, new_pitch, attack_presses=int(self.last_attack == self.tick),
                          right_click=RightClick(int(use and not own.blocking), use))


CYCLE_PRESETS = {
    "ReentryCycle": CycleParameters(exit_gap=10., jump_gap=7., lead=6., coast_at=2.7,
                                    descent=.15, block="after", cadence=1, sprint="reset", fallback=True),
    "ReentryCycleEarly": CycleParameters(exit_gap=10., jump_gap=7., lead=6., coast_at=2.7,
                                         descent=.02, block="after", cadence=1, back_delay=0,
                                         sprint="reset", fallback=True),
}
