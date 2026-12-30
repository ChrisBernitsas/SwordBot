"""Client-visible re-entry specialist for offline combat evaluation."""

from collections import Counter
from dataclasses import dataclass, replace
from random import Random

from learning.combat_space import ClickBudget, CombatSpec
from learning.curriculum_env import bearing
from learning.human_reentry import turn, wrap
from physics.duel import DuelAction
from physics.fixed_rule import has_pick
from physics.item_use import RightClick
from physics.movement import MovementInput


@dataclass(frozen=True)
class ReentryParameters:
    launch_gap: float = 6.55
    run_gap: float = 9.
    back_gap: float = 5.
    back_ticks: int = 7
    block_ticks: int = 2
    trade_ticks: int = 7
    hurt_limit: int = 3
    sprint_off_ticks: int = 1
    exit: str = "mixed"
    exit_jump: bool = True
    jump_reset: bool = False
    lead: float = 4.
    yaw_cap: int = 90
    block_order: str = "attack_first"
    release_w_ticks: int = 0
    back_delay: int = 0
    turn_delay: int = 0
    launch_wait: int = 0


PARAMETER_PRESETS = {
    "ReentryMixed": ReentryParameters(),
    "ReentryRun": ReentryParameters(exit="run"),
    "ReentryBack": ReentryParameters(exit="back", back_ticks=22, back_gap=5.6),
    # Preserved search finalists. Search defaults and future selectors remain independent.
    "ReentrySelective": ReentryParameters(launch_gap=6.6, run_gap=9.4, back_gap=5.9, back_ticks=21,
                                           trade_ticks=3, hurt_limit=1, exit="back", exit_jump=False,
                                           lead=7., yaw_cap=65),
    "ReentryPressure": ReentryParameters(launch_gap=6.6, run_gap=8.5, back_gap=4.1, back_ticks=21,
                                         block_ticks=1, trade_ticks=11, hurt_limit=7, sprint_off_ticks=0,
                                         exit_jump=False, yaw_cap=180),
}


class ReentrySpecialist:
    """Bounded exit and exchange phases with local pick and cooldown gates."""

    def __init__(self, seed, parameters=ReentryParameters()):
        self.p = parameters
        if parameters.exit not in ("run", "back", "mixed"):
            raise ValueError("expected a run, back or mixed exit")
        if parameters.block_order not in ("attack_first", "block_first", "no_block"):
            raise ValueError("unknown sword-use ordering")
        self.side = Random(seed).choice((-1, 1))
        self.phase, self.age, self.tick = "approach", 0, 0
        self.last_click, self.last_gap, self.closing = -100, None, 0.
        self.airborne = False
        self.launch_ready = 0

    def enter(self, phase):
        self.phase, self.age = phase, 0
        self.launch_ready = 0
        if phase == "leap":
            self.airborne = False
        elif phase == "run":
            self.side = -self.side

    def act(self, observation, click_available=True, received_velocity=False):
        own, foe = observation.own, observation.opponent
        p = self.p
        dx, _, dz, gap, yaw_error, pitch_error = bearing(observation)
        motion = own.movement
        vx, vy, vz = motion.velocity
        ground = motion.on_ground
        outward = -(dx*vx + dz*vz)/gap if gap else 0.
        if self.last_gap is not None:
            self.closing = .55*self.closing + .45*(self.last_gap-gap)
        self.last_gap = gap
        self.tick += 1
        self.age += 1
        since = self.tick-self.last_click

        if self.phase == "exchange" and (gap >= p.back_gap or self.age >= p.trade_ticks + p.turn_delay):
            if p.exit == "back" or p.exit == "mixed" and outward > .16:
                self.enter("back")
            else:
                self.enter("run")
        if self.phase == "back" and (gap >= p.run_gap-.9 or self.age >= p.back_ticks):
            self.enter("approach" if gap >= p.launch_gap-.6 or p.exit == "back" else "run")
        if self.phase == "run" and ((gap >= p.run_gap and self.age >= 5) or self.age >= 28):
            self.enter("approach")

        forward = back = jump = swing = use = lateral = False
        sprint = True
        if self.phase == "run":
            yaw_error, pitch_error = wrap(yaw_error+180+self.side*8), -own.pitch
            forward = abs(yaw_error) < 85
            back = not forward
            jump = p.exit_jump and ground and abs(yaw_error) < 30 and gap >= 3.4
        elif self.phase in ("exchange", "back"):
            back = self.phase == "back" or since > p.back_delay and (gap < 2.75 or since <= p.block_ticks)
            lateral = self.phase == "exchange" and gap < 3.1
            forward = not back and gap > 3.05 and since > p.release_w_ticks
            sprint = not back and gap > 3.05 and since > p.sprint_off_ticks
            swing = foe.hurt_time <= p.hurt_limit
            use = gap <= 3.65 and (since <= p.block_ticks or not swing and self.age <= p.block_ticks+2)
        else:
            # Smooth visible closure adjusts takeoff without consulting the actual transport delay.
            launch = max(4.1, min(8.1, p.launch_gap + p.lead*(self.closing-.44)))
            forward = abs(yaw_error) <= 85 and (gap >= 2.45 or self.phase == "leap")
            if self.phase == "approach":
                eligible = ground and motion.jump_ticks <= 1 and 3.35 < gap <= launch and abs(yaw_error) <= 32
                self.launch_ready = self.launch_ready+1 if eligible else 0
                jump = self.launch_ready > p.launch_wait
                if jump:
                    self.enter("leap")
                swing = gap <= 3.35 and (ground or vy < -.035)
            else:
                self.airborne |= not ground
                swing = vy < -.035 or ground and self.airborne
                if (ground and self.airborne or self.age >= 17) and gap > 3.45:
                    self.enter("approach")
            if p.block_order == "block_first" and self.phase == "leap" and not ground and vy >= -.035:
                use = gap <= 4.
        if p.block_order == "no_block":
            use = False
        if p.jump_reset and received_velocity and ground and motion.jump_ticks <= 1 and self.phase != "run":
            jump = True

        yaw, pitch = turn(own.yaw, own.pitch, yaw_error, pitch_error, p.yaw_cap)
        tap = click_available and swing and not use and not own.blocking and since >= 2 and (
            foe.hurt_time <= p.hurt_limit or not ground and vy < -.035
        ) and has_pick(observation, yaw, pitch)
        if tap:
            self.last_click = self.tick
            if self.phase in ("approach", "leap"):
                self.enter("exchange")
                # The client dispatch consumes the attack before a fresh use press.
                use = p.block_ticks > 0 and p.block_order == "attack_first"
        return DuelAction(MovementInput(forward=forward, back=back,
                          left=lateral and self.side < 0, right=lateral and self.side > 0,
                          jump=jump, sprint=sprint), yaw, pitch, attack_presses=int(tap),
                          right_click=RightClick(int(use and not own.blocking), use))


class CappedScript:
    """Use the same one-second window as policies, on the local decision clock."""

    def __init__(self, controller, cap):
        self.controller = controller
        self.budget = ClickBudget(CombatSpec(max_attack_presses=3, clicks_per_second=cap))
        self.time_ns = None
        self.velocity_total = 0
        self.received_velocity = False
        self.counts = Counter()

    def encode(self, _, feedback):
        self.time_ns = feedback.time_ns
        self.received_velocity = feedback.velocity_total > self.velocity_total
        self.velocity_total = feedback.velocity_total
        return ()

    def act(self, obs):
        remaining, _ = self.budget.at(self.time_ns)
        phase = self.controller.phase
        if isinstance(self.controller, ReentrySpecialist):
            action = self.controller.act(obs, remaining > 0, self.received_velocity)
        else:
            action = self.controller.act(obs)
            if action.attack_presses > remaining:
                action = replace(action, attack_presses=remaining)
        self.budget.spend(self.time_ns, action.attack_presses)
        self.counts.update(decisions=1, presses=action.attack_presses,
                           tap_and_use=bool(action.attack_presses and action.right_click.presses),
                           velocity_jump=self.received_velocity and action.movement.jump)
        if phase != self.controller.phase:
            self.counts[f"enter_{self.controller.phase}"] += 1
        return action
