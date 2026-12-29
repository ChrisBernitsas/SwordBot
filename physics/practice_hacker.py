"""PracticeHacker adapted from robbiebusinessacc/rl-mc-pvp-bot (MIT)."""

from math import atan2, degrees, floor, hypot, sqrt

from physics._math import float32
from physics.duel import DuelAction, Observation
from physics.movement import MovementInput
from physics.scripted import _JavaRandom

CAMERA_BINS = (-30, -15, -7, -3, -1, 0, 1, 3, 7, 15, 30)


def _camera(error):
    return min(CAMERA_BINS, key=lambda angle: abs(error - angle))


class PracticeHacker:
    """Optional observation-only P4 sparring controller."""

    def __init__(self, seed=0, *, sensitivity=.5):
        if not 0 <= sensitivity <= 1:
            raise ValueError("mouse sensitivity must be in [0, 1]")
        self.rng = _JavaRandom(seed)
        f = float32(float32(float32(sensitivity) * float32(.6)) + float32(.2))
        self.scale = float32(float32(float32(f * f) * f) * 8)
        self.mouse_degrees = float32(self.scale * float32(.15))
        self.reset()

    def _switch_strafe(self):
        self.strafe_dir = 1 if self.rng.bits(1) else -1
        self.strafe_ticks = 10 + self.rng.next_int(40)

    def reset(self):
        self.cooldown = self.crit_phase = self.tap_phase = self.previous_hurt = 0
        self._switch_strafe()
        self.hop_ticks = 20 + self.rng.next_int(40)

    def act(self, observation: Observation) -> DuelAction:
        own, target = observation.own, observation.opponent
        dx, dy, dz = (other - me for other, me in zip(target.feet, own.movement.position))
        distance = sqrt(dx * dx + dy * dy + dz * dz)
        yaw = (degrees(atan2(-dx, dz)) - own.yaw + 180) % 360 - 180
        pitch = -degrees(atan2(dy + .9 - own.movement.eye_height, hypot(dx, dz))) - own.pitch
        noise = 1.5 * self.rng.gaussian()
        yaw_delta, pitch_delta = _camera(yaw + noise), _camera(pitch + .5 * noise)
        forward, back, sprint = distance > 2.8, distance < 2, distance > 3.2
        self.strafe_ticks -= 1
        if self.strafe_ticks <= 0:
            self._switch_strafe()
        left, right = distance < 3.2 and self.strafe_dir < 0, distance < 3.2 and self.strafe_dir > 0

        ground, hurt = own.movement.on_ground, target.hurt_time
        self.hop_ticks -= 1
        hop = self.hop_ticks <= 0 and ground
        if hop:
            self.hop_ticks = 20 + self.rng.next_int(40)
        if ground and 1.8 < distance < 2.8 and hurt == 0 and self.crit_phase == 0 and self.rng.uniform() < .04:
            self.crit_phase = 9
        in_crit = self.crit_phase > 0
        jump = self.crit_phase == 9 if in_crit else hop
        self.crit_phase -= int(in_crit)

        self.cooldown = max(self.cooldown - 1, 0)
        aim_distance = max(distance, .5)
        aimed = abs(yaw) < degrees(atan2(.35, aim_distance)) and abs(pitch) < degrees(atan2(1.05, aim_distance))
        crit_window = in_crit and self.crit_phase <= 4 and not ground
        attack = self.cooldown == 0 and distance < 3.05 and aimed and (hurt == 0 or crit_window)
        if attack:
            self.cooldown = 2

        if hurt > self.previous_hurt:
            self.tap_phase = 2
        self.previous_hurt = hurt
        if self.tap_phase == 2:
            forward = back = False
        if self.tap_phase == 1:
            forward, sprint, back = True, True, False
        self.tap_phase = max(self.tap_phase - 1, 0)
        mouse_x = floor(float32(yaw_delta / self.mouse_degrees) + .5)
        mouse_y = floor(float32(-pitch_delta / self.mouse_degrees) + .5)
        return DuelAction(
            movement=MovementInput(forward=forward, back=back, left=left, right=right, jump=jump, sprint=sprint),
            yaw=float32(own.yaw + float32(float32(mouse_x * self.scale) * float32(.15))),
            pitch=max(-90, min(90, float32(own.pitch - float32(float32(mouse_y * self.scale) * float32(.15))))),
            attack_presses=int(attack),
        )
