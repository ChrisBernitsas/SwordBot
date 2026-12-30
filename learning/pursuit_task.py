"""Short, scored pursuit episodes with observation-only fleeing opponents."""

from math import dist
from random import Random

from learning.curriculum_env import Match, bearing, controls, navigation_value
from learning.engagement_benchmark import gap_projection
from learning.engagement_opponents import facing
from learning.pilot_env import scenario
from learning.pursuit_probe import pursuit_choice
from physics.duel import DuelAction, EndReason, Outcome, TargetingYaw
from physics.fixed_rule import has_pick
from physics.geometry import player_bounds
from physics.movement import MovementInput

STYLES = ("walk", "turn", "strafe", "slow")
HORIZON = 76
BASES = {"calibration": 148_000_000, "dev": 149_000_000, "final": 150_000_000,
         "demo": 152_000_000}


class Escape:
    def __init__(self, style, seed):
        self.style = style
        self.tick = 0
        rng = Random(seed)
        self.sign = rng.choice((-1, 1))
        self.bend = rng.randint(7, 15)

    def act(self, obs):
        self.tick += 1
        _, _, _, _, toward, _ = bearing(obs)
        angle = self.sign * 32 if self.style == "turn" and self.tick >= self.bend else 0
        side = self.style == "strafe"
        yaw, pitch = facing(obs, toward + 180 + angle - (self.sign * 22 if side else 0), -obs.own.pitch)
        sprint = self.style == "sprint" or self.style == "slow" and self.tick < self.bend
        # A short release before walking cancels the ordinary sprint latch.
        forward = not (self.style == "slow" and self.bend <= self.tick < self.bend + 2)
        return DuelAction(MovementInput(forward=forward, left=side and self.sign > 0,
                                        right=side and self.sign < 0, sprint=sprint), yaw, pitch)


def reach(first, second):
    """A ray could reach the expanded target box within 3 blocks at ideal aim."""
    box = player_bounds(second).expanded(.10000000149)
    eye = (first[0], first[1] + 1.620000004768, first[2])
    nearest = tuple(min(max(x, lo), hi) for x, lo, hi in zip(eye, box.minimum, box.maximum))
    return dist(eye, nearest) <= 3


def jobs(split, pairs):
    styles = (*STYLES, "sprint") if split == "calibration" else STYLES
    for i in range(pairs):
        for side in (0, 1):
            for style in styles:
                yield BASES[split] + i, side, style, (45, 75)[i % 2], (75, 150)[i % 5 == 4]


class PursuitMatch(Match):
    def __init__(self, job, *, short, client_feedback=False):
        seed, slot, self.style, angle, rtt = job
        game, seeds, _ = scenario(seed, bool(slot), rtt, TargetingYaw.BODY,
                                 half_separation=(2.25, 4.), yaw_offset=angle,
                                 yaw_bias=(0., 180.), max_ticks=HORIZON,
                                 approach_motion=((.06, 0), (-.12, 0)), client_feedback=client_feedback)
        super().__init__(game, slot, Escape(self.style, seeds[1]).act, seed)
        self.short = short
        self.pos = self.positions()
        self.gap = gap_projection(self.pos, self.pos)[0]
        self.first_reach = self.first_server_reach = self.first_aim = self.first_damage = None
        self.visible_gap = bearing(game.observe(slot))[3]
        self.aim_count = self.decisions = self.out_taps = 0

    def positions(self):
        return tuple(self.scheduler.duel.server[i].feet for i in (self.player, 1 - self.player))

    def sample(self, obs, choice):
        action = controls(obs, choice)
        _, _, _, gap, dyaw, dpitch = bearing(obs)
        dyaw = (dyaw - action.yaw + obs.own.yaw + 180) % 360 - 180
        dpitch -= action.pitch - obs.own.pitch
        self.decisions += 1
        self.aim_count = self.aim_count + 1 if abs(dyaw) <= 15 and abs(dpitch) <= 8 else 0
        if self.aim_count == 3 and self.first_aim is None:
            self.first_aim = self.decisions
        self.out_taps += action.attack_presses and gap > 3.6
        if self.first_reach is None and has_pick(obs, action.yaw, action.pitch):
            self.first_reach = self.ticks + 1

    def finish_tick(self, frame, shaping):
        prior_reward = self.reward
        super().finish_tick(frame, False)
        pos = self.positions()
        gap, _, _ = gap_projection(self.pos, pos)
        if self.first_server_reach is None and reach(*pos):
            self.first_server_reach = self.ticks
        reached = self.first_reach is not None
        if self.hits and self.first_damage is None:
            self.first_damage = self.ticks
        if self.short:
            # Replace the normal duel reward for this task. Undo the parent
            # reward before adding bounded gap/aim progress and contact payoff.
            inherited = self.reward - prior_reward
            obs = self.scheduler.observe(self.player)
            visible_gap = bearing(obs)[3]
            potential = 0. if reached or self.outcome else navigation_value(obs)
            reward = -.006 + .10 * (self.visible_gap - visible_gap) + potential - self.potential
            self.visible_gap = visible_gap
            if reached:
                reward += 1
                self.outcome = Outcome(EndReason.TIMEOUT, self.player)
            elif self.outcome:
                reward -= 1
            self.potential = potential
            self.reward = prior_reward + reward
            if self.trajectory:
                self.trajectory[-1].reward += reward - inherited
        self.gap, self.pos = gap, pos

    def result(self):
        return dict(**super().result(), style=self.style, reach_tick=self.first_reach, server_reach_tick=self.first_server_reach,
                    aim_decisions=self.first_aim, damage_tick=self.first_damage,
                    out_taps=self.out_taps)


def direct(job, *, collect=False, attack=True):
    from learning.curriculum_env import Features

    match = PursuitMatch(job, short=False)
    features = Features()
    previous = (0.,) * 7
    records = []

    def act(player, _, obs):
        nonlocal previous
        if player != match.player:
            return match.rival(obs)
        choice = pursuit_choice(obs)
        if not attack:
            choice = (*choice[:-1], 0)
        if collect and match.first_reach is None:
            base = features.encode(obs)
            records.append(((*base, *previous, 0.), choice, (1., 1., 1., 1., 0., 1., 0.)))
            features.last_action = choice
            previous = base[-7:]
        match.sample(obs, choice)
        action = controls(obs, choice)
        match.taps += action.attack_presses
        return action

    while not match.outcome and (not collect or match.first_reach is None):
        match.finish_tick(match.scheduler.step_observed(act), False)
    return records if collect else match.result()
