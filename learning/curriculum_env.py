"""Independent input heads and observation-only sparring opponents."""

from collections import Counter
from dataclasses import replace
from math import atan2, cos, degrees, hypot, radians, sin
from random import Random

from physics._math import float32
from physics.duel import AttackIntent, DuelAction
from physics.fixed_rule import has_pick
from physics.movement import MovementInput
from physics.scheduler import Stage
from physics.scripted import ScriptedOpponent

YAW = (-180, -72, -24, -8, 0, 8, 24, 72, 180)
PITCH = (-72, -24, -8, 0, 8, 24, 72)
HEADS = (len(YAW), len(PITCH), 3, 3, 2, 2, 2)
HEAD_NAMES = ("yaw_counts", "pitch_counts", "forward", "strafe", "jump", "sprint", "attack")
IDLE = (4, 3, 0, 0, 0, 0, 0)
FEATURES = 30
STAGES = ("Passive", "Limited", "Retaliation", "Easy")
# win floor and timeout ceiling required for both greedy and sampled validation
GATES = ((.90, .10), (.75, .15), (.65, .20), (.55, .20))


def bearing(observation):
    own = observation.own
    dx, dy, dz = (b - a for a, b in zip(own.movement.position, observation.opponent.feet))
    distance = hypot(dx, dz)
    eye = own.movement.position[1] + own.movement.eye_height
    target_y = observation.opponent.feet[1]
    aim_y = min(max(eye, target_y + .4), target_y + 1.5)
    error = (degrees(atan2(-dx, dz)) - own.yaw + 180) % 360 - 180
    pitch = -degrees(atan2(aim_y - eye, distance)) - own.pitch
    return dx, dy, dz, distance, error, pitch


class Features:
    def __init__(self):
        self.previous = None
        self.last_action = IDLE

    def encode(self, observation):
        own, remote = observation.own, observation.opponent
        dx, dy, dz, distance, yaw_error, pitch_error = bearing(observation)
        here = dx, dy, dz
        ddx, ddy, ddz = (0., 0., 0.) if self.previous is None else tuple(
            b - a for a, b in zip(self.previous, here))
        self.previous = here
        sine, cosine = sin(radians(own.yaw)), cos(radians(own.yaw))
        orientation = radians(remote.yaw - own.yaw)
        vx, vy, vz = own.movement.velocity
        yaw, pitch, travel, strafe, jump, sprint, attack = self.last_action
        return tuple(max(-2., min(2., float(x))) for x in (
            distance / 4, sin(radians(yaw_error)), cos(radians(yaw_error)), pitch_error / 45,
            (dx * cosine + dz * sine) / 4, dy / 2, (dz * cosine - dx * sine) / 4,
            vx * cosine + vz * sine, vy, vz * cosine - vx * sine,
            ddx * cosine + ddz * sine, ddy, ddz * cosine - ddx * sine,
            own.health / 20, own.hurt_time / 10, own.movement.on_ground, own.movement.sprinting,
            own.pitch / 90, remote.hurt_time / 10, remote.on_ground, remote.sprinting,
            sin(orientation), cos(orientation),
            YAW[yaw] / 180, PITCH[pitch] / 72, (0, 1, -1)[travel], (0, 1, -1)[strafe],
            jump, sprint, attack,
        ))


def controls(observation, choices):
    """Decode mouse counts (sensitivity .5) and key states without a reference policy."""
    yaw, pitch, travel, strafe, jump, sprint, attack = choices
    return DuelAction(
        movement=MovementInput(forward=travel == 1, back=travel == 2, right=strafe == 1, left=strafe == 2,
                               jump=bool(jump), sprint=bool(sprint)),
        yaw=float32(observation.own.yaw + YAW[yaw] * .15),
        pitch=max(-90., min(90., float32(observation.own.pitch + PITCH[pitch] * .15))),
        attack_presses=attack,
    )


def navigation_value(observation):
    """Bounded client-visible guidance, paid as a potential difference."""
    _, _, _, distance, yaw_error, pitch_error = bearing(observation)
    aim = 1 - min(1, abs(yaw_error) / 90 + abs(pitch_error) / 45)
    spacing = 1 - min(1, abs(distance - 2.5) / 4)
    return .045 * aim + .035 * spacing


def reward_delta(dealt, received, outcome, player, health):
    """On failure charge any remaining own HP once, so waiting cannot save the loss charge."""
    reward = .30 * dealt / 20 - .30 * received / 20
    if outcome:
        if outcome.winner == player:
            reward += 1
        else:
            reward -= 1 + .30 * health / 20
    return reward


class Retaliator:
    """Observation-only opponent with explicitly capped pursuit and tapping."""

    def __init__(self, style, seed):
        self.style = style
        self.delay = {"Limited": 24, "Retaliation": 12, "Counterstep": 9}[style]
        self.ticks = 0
        self.last_tap = -self.delay
        self.turn = ScriptedOpponent("Easy" if style == "Limited" else "Medium", seed=seed)
        self.side = Random(seed).choice((False, True))

    def act(self, observation):
        self.ticks += 1
        reference = self.turn.act(observation)
        distance = bearing(observation)[3]
        tap = (self.ticks >= self.delay and self.ticks - self.last_tap >= self.delay
               and observation.opponent.hurt_time <= 2
               and has_pick(observation, reference.yaw, reference.pitch))
        if tap:
            self.last_tap = self.ticks
        drift = self.style == "Counterstep" and distance < 3.1
        forward = self.style != "Limited" and distance > (3 if drift else 2.6)
        return replace(reference, attack_presses=int(tap), movement=MovementInput(
            forward=forward, back=drift and distance < 2.1,
            left=drift and self.side, right=drift and not self.side, sprint=forward))


def opponent_for(style, seed):
    if style == "Passive":
        return lambda _: DuelAction()
    if style in ("Limited", "Retaliation", "Counterstep"):
        return Retaliator(style, seed).act
    return ScriptedOpponent(style, seed=seed).act


class Match:
    def __init__(self, scheduler, player, rival, sample_seed):
        self.scheduler = scheduler
        self.player = player
        self.rival = rival
        self.sample_seed = sample_seed
        self.features = Features()
        self.trajectory = []
        self.actions = [Counter() for _ in HEADS]
        self.dealt = self.received = self.reward = 0.
        self.starting_health = tuple(scheduler.duel.server[i].damage.health for i in (player, 1 - player))
        self.taps = self.requests = self.hits = 0
        self.potential = navigation_value(scheduler.observe(player))
        self.outcome = None
        self.ticks = 0

    def finish_tick(self, frame, shaping):
        self.ticks = frame.server.tick
        self.outcome = frame.server.outcome
        own, other = (self.scheduler.duel.server[i].damage.health for i in (self.player, 1 - self.player))
        dealt, received = self.starting_health[1] - other, self.starting_health[0] - own
        reward = self.step_reward(dealt, received, own, shaping)
        self.reward += reward
        if self.trajectory:
            self.trajectory[-1].reward += reward
        self.dealt, self.received = dealt, received
        self.requests += sum(event.packet.to_server and event.packet.player == self.player
                             and event.stage is Stage.GENERATED and isinstance(event.packet.payload, AttackIntent)
                             for event in frame.packets)
        self.hits += sum(event.intent.attacker == self.player and event.damage.accepted for event in frame.server.attacks)

    def step_reward(self, dealt, received, own_health, shaping):
        reward = reward_delta(dealt - self.dealt, received - self.received, self.outcome, self.player, own_health)
        if shaping:
            potential = 0 if self.outcome else navigation_value(self.scheduler.observe(self.player))
            reward += potential - self.potential
            self.potential = potential
        return reward

    def result(self):
        return dict(seed=self.sample_seed, side=self.player, ticks=self.ticks, dealt=self.dealt,
                    received=self.received, reward=self.reward, taps=self.taps, requests=self.requests,
                    hits=self.hits, win=self.outcome.winner == self.player, timeout=self.outcome.winner is None)
