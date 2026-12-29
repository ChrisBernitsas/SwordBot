"""Simulation-only port of the four local SwordBot reference opponents."""

import math
from collections import deque
from dataclasses import dataclass

from physics._math import Vec3, float32
from physics.duel import DuelAction, Observation
from physics.movement import MovementInput


@dataclass(frozen=True)
class Difficulty:
    delay: int
    max_yaw: float
    max_pitch: float
    noise: float
    w_tap: bool
    strafe: bool
    jump_reset: bool


LEVELS = {
    "Easy": Difficulty(4, 12, 8, .25, False, False, False),
    "Medium": Difficulty(2, 25, 15, .12, True, True, False),
    "Hard": Difficulty(1, 40, 25, .05, True, True, True),
    "Max": Difficulty(0, 60, 40, 0, True, True, True),
}


class _JavaRandom:
    """The java.util.Random stream used by BotBrain, including its Gaussian cache."""

    _MULTIPLIER = 0x5DEECE66D
    _MASK = (1 << 48) - 1

    def __init__(self, seed: int):
        self.state = (seed ^ self._MULTIPLIER) & self._MASK
        self.cached = None

    def bits(self, n: int) -> int:
        self.state = (self.state * self._MULTIPLIER + 11) & self._MASK
        return self.state >> (48 - n)

    def strafe_ticks(self) -> int:
        return self.next_int(12)

    def next_int(self, bound: int) -> int:
        # Match Random.nextInt, including rejection of the incomplete last bucket.
        if bound & (bound - 1) == 0:
            return bound * self.bits(31) >> 31
        while True:
            value = self.bits(31)
            if value < (1 << 31) - (1 << 31) % bound:
                return value % bound

    def uniform(self) -> float:
        return ((self.bits(26) << 27) + self.bits(27)) / (1 << 53)

    def gaussian(self) -> float:
        if self.cached is not None:
            value, self.cached = self.cached, None
            return value
        while True:
            x, y = 2 * self.uniform() - 1, 2 * self.uniform() - 1
            squared = x * x + y * y
            if 0 < squared < 1:
                scale = math.sqrt(-2 * math.log(squared) / squared)
                self.cached = y * scale
                return x * scale


def _clamp(value: float, low: float, high: float) -> float:
    return min(max(value, low), high)


def _bot_ray_hits(eyes: Vec3, yaw: float, pitch: float, target: Vec3) -> bool:
    """BotBrain's click prefilter. The simulator still runs the vanilla picker."""
    yr, pr = math.radians(yaw), math.radians(pitch)
    direction = -math.sin(yr) * math.cos(pr), -math.sin(pr), math.cos(yr) * math.cos(pr)
    near, far = 0.0, 3.0
    x, y, z = target
    for origin, axis, low, high in zip(eyes, direction, (x - .4, y - .1, z - .4), (x + .4, y + 1.9, z + .4)):
        if abs(axis) < 1e-9:
            if not low <= origin <= high:
                return False
            continue
        first, second = (low - origin) / axis, (high - origin) / axis
        near = max(near, min(first, second))
        far = min(far, max(first, second))
        if near > far:
            return False
    return True


class ScriptedOpponent:
    """Stateful opponent that consumes only a simulated client's applied observation."""

    def __init__(self, level: str, *, seed: int = 0, sensitivity: float = .5):
        if level not in LEVELS:
            raise ValueError(f"unknown difficulty {level!r}")
        if not 0 <= sensitivity <= 1:
            raise ValueError("mouse sensitivity must be in [0, 1]")
        self.difficulty = LEVELS[level]
        self._history = deque(maxlen=self.difficulty.delay + 1)
        self._rng = _JavaRandom(seed)
        self._strafe_ticks = 0
        self._since_click = 100
        self._strafe_right = False
        self._noise = (0.0, 0.0, 0.0)
        factor = float32(float32(float32(sensitivity) * float32(.6)) + float32(.2))
        self._mouse_scale = float32(float32(float32(factor * factor) * factor) * 8)
        self._mouse_degrees = float32(self._mouse_scale * float32(.15))

    def act(self, observation: Observation) -> DuelAction:
        own, opponent = observation.own, observation.opponent
        level = self.difficulty
        self._since_click += 1
        self._history.append(opponent.feet)
        self._strafe_ticks -= 1
        if self._strafe_ticks < 0:
            self._strafe_ticks = 6 + self._rng.strafe_ticks()
            self._strafe_right = bool(self._rng.bits(1))
            self._noise = tuple(self._rng.gaussian() * level.noise for _ in range(3))

        x, y, z = own.movement.position
        eyes = x, y + float32(1.62), z
        seen_x, seen_y, seen_z = self._history[0]
        nx, ny, nz = self._noise
        dx = seen_x + nx - x
        dy = _clamp(eyes[1], seen_y + .4, seen_y + 1.5) + ny - eyes[1]
        dz = seen_z + nz - z
        want_yaw = float32(float32(math.degrees(math.atan2(dz, dx))) - 90)
        want_pitch = float32(-math.degrees(math.atan2(dy, math.sqrt(dx * dx + dz * dz))))
        yaw_error = (float32(want_yaw - own.yaw) + 180) % 360 - 180
        yaw_delta = _clamp(yaw_error, -level.max_yaw, level.max_yaw)
        pitch_delta = _clamp(float32(want_pitch - own.pitch), -level.max_pitch, level.max_pitch)
        head = own.yaw if own.head_yaw is None else own.head_yaw
        attack = opponent.hurt_time <= 1 and self._since_click >= 2 and _bot_ray_hits(
            eyes, head, float32(own.pitch + pitch_delta), opponent.feet,
        )
        if attack:
            self._since_click = 0
        tx, _, tz = opponent.feet
        strafe = level.strafe and (tx - x) ** 2 + (tz - z) ** 2 < 25
        mouse_x = math.floor(float32(yaw_delta / self._mouse_degrees) + .5)
        mouse_y = math.floor(float32(-pitch_delta / self._mouse_degrees) + .5)
        return DuelAction(
            movement=MovementInput(forward=not (level.w_tap and attack),
                                   left=strafe and not self._strafe_right, right=strafe and self._strafe_right,
                                   jump=level.jump_reset and own.hurt_time == 10 and own.movement.on_ground,
                                   sprint=True),
            yaw=float32(own.yaw + float32(mouse_x * self._mouse_scale) * .15),
            pitch=_clamp(float32(own.pitch - float32(mouse_y * self._mouse_scale) * .15), -90, 90),
            attack_presses=int(attack),
        )
