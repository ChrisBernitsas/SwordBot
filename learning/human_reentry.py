"""Observation-only turn-out, sprint return and critical strike benchmark."""

from random import Random

from learning.curriculum_env import PITCH, YAW, bearing
from physics._math import float32
from physics.duel import DuelAction
from physics.fixed_rule import has_pick
from physics.item_use import RightClick
from physics.movement import MovementInput


def wrap(angle):
    return (angle + 180) % 360 - 180


def turn(yaw, pitch, yaw_error, pitch_error, cap):
    """Preserve the legacy inner yaw bins and pitch bins, widening only yaw."""
    if not 27 <= cap <= 180:
        raise ValueError("yaw cap must be between 27 and 180 degrees")
    bins = tuple(count * .15 for count in YAW)
    yaw_error = wrap(yaw_error)
    if abs(yaw_error) > 27 and cap > 27:
        yaw_delta = max(-int(cap / .15), min(int(cap / .15), round(yaw_error / .15))) * .15
    else:
        yaw_delta = min(bins, key=lambda val: abs(val - yaw_error))
    pitch_delta = min((n * .15 for n in PITCH), key=lambda val: abs(val - pitch_error))
    return float32(yaw + yaw_delta), max(-90., min(90., float32(pitch + pitch_delta)))


class HumanReentry:
    """Causal recreation with bounded exits and separate hit, block and travel inputs."""

    def __init__(self, seed=0, *, yaw_cap=65):
        self.yaw_cap = yaw_cap
        self.side = Random(seed).choice((-1, 1))
        self.phase = "approach"
        self.age = 0
        self.tick = 0
        self.prev_own = self.prev_foe = 0
        self.recent_taken = -100
        self.last_click = -100
        self.swing_start = None
        self.airborne = False

    def enter(self, phase):
        self.phase, self.age = phase, 0
        if phase == "strike":
            self.swing_start = None
            self.airborne = False
        if phase == "exit":
            self.side = -self.side

    def act(self, observation):
        own, other = observation.own, observation.opponent
        dx, _, dz, gap, yaw_error, pitch_error = bearing(observation)
        self.tick += 1
        self.age += 1
        ground, vy = own.movement.on_ground, own.movement.velocity[1]
        taken = own.hurt_time > self.prev_own
        target_hurt = other.hurt_time > self.prev_foe
        self.prev_own, self.prev_foe = own.hurt_time, other.hurt_time

        if taken:
            if self.phase == "strike" and self.tick - self.recent_taken <= 20 and not target_hurt:
                self.enter("back")
            self.recent_taken = self.tick

        forward, back, jump, use, want_tap = True, False, False, False, False
        if self.phase == "approach":
            if gap <= 6.2 and abs(yaw_error) < 35:
                if ground:
                    jump = True
                    self.enter("strike")
                elif gap <= 3.4:
                    self.enter("strike")
        elif self.phase == "strike":
            self.airborne |= not ground
            spent = self.tick - self.swing_start if self.swing_start is not None else None
            want_tap = ((vy < -.035 and not ground) or (ground and self.airborne)
                        or (taken and gap < 3.25))
            # Short post-tap use during a trade. Never infer a confirmed hit from a tap.
            use = spent == 1 and gap < 3.7 and not ground
            if spent is not None and (spent >= 4 or (spent >= 2 and target_hurt and gap > 3.2)):
                vx, _, vz = own.movement.velocity
                # If already sliding outward while facing the target, keep the target
                # in view and make space with S. Otherwise turn and sprint away.
                outward = -(vx * dx + vz * dz) / gap if gap else 0.
                back_slide = outward > .30 and own.hurt_time >= 7 and abs(yaw_error) <= 45
                self.enter("back" if back_slide else "exit")
                want_tap = False
            elif self.age >= 19:
                self.enter("exit")
                want_tap = False
        elif self.phase == "back":
            forward, back, want_tap = False, True, True
            if gap >= 6.9 or self.age >= 15:
                self.enter("approach" if gap >= 5.3 else "exit")
        elif self.phase == "exit":
            if (self.age >= 6 and gap >= 8.7) or self.age >= 35:
                self.enter("approach")
            else:
                yaw_error = wrap(yaw_error + 180 + 12 * self.side)
                pitch_error = -own.pitch
                forward, back = abs(yaw_error) <= 95, abs(yaw_error) > 95

        yaw, pitch = turn(own.yaw, own.pitch, yaw_error, pitch_error, self.yaw_cap)
        tap = (want_tap and not use and not own.blocking and self.tick - self.last_click >= 2
               and has_pick(observation, yaw, pitch))
        if tap:
            self.last_click = self.tick
            if self.phase == "strike" and self.swing_start is None:
                self.swing_start = self.tick

        return DuelAction(MovementInput(forward=forward, back=back, jump=jump, sprint=True),
                          yaw, pitch, attack_presses=int(tap),
                          right_click=RightClick(int(use and not own.blocking), use))


class TunedSpacer:
    """Preserved spacer-probe strategy, with only the optional yaw envelope changed."""

    def __init__(self, params, seed, *, yaw_cap=27):
        self.p = params
        self.yaw_cap = yaw_cap
        self.rng = Random(seed)
        self.tick = 0
        self.prev_own = self.prev_foe = 0
        self.last_taken = -999
        self.since_click = 100
        self.side = self.rng.choice((-1, 1))
        self.enter("approach")

    def enter(self, phase):
        self.phase, self.age, self.airborne, self.landed_at = phase, 0, False, None

    def act(self, observation):
        p, own, foe = self.p, observation.own, observation.opponent
        _, _, _, gap, yaw_error, pitch_error = bearing(observation)
        self.tick += 1
        self.age += 1
        self.since_click += 1
        ground, rising = own.movement.on_ground, own.movement.velocity[1]
        taken, landed = own.hurt_time > self.prev_own, foe.hurt_time > self.prev_foe
        self.prev_own, self.prev_foe = own.hurt_time, foe.hurt_time
        if landed:
            self.last_taken = -999
        if taken:
            if self.tick - self.last_taken <= p["combo_window"] and not landed and self.phase != "back":
                self.enter("trade")
            self.last_taken = self.tick

        forward, jump, block, swing = 1, False, False, False
        if self.phase == "approach":
            block = p["use_block"] and gap <= p["block_gap"]
            if ground and abs(yaw_error) <= 45 and gap <= p["jump_gap"]:
                jump = True
                self.enter("strike")
        elif self.phase == "strike":
            self.airborne |= not ground
            descending = not ground and rising < -.04
            release = gap <= p["release_gap"] and (rising < p["release_vy"] or (ground and self.airborne))
            block = p["use_block"] and gap <= p["block_gap"] and not release and self.landed_at is None
            swing = self.landed_at is None and (descending or p["early_hit"] or (ground and self.airborne))
            if landed and self.landed_at is None:
                self.landed_at = self.tick
            if self.landed_at is not None and self.tick - self.landed_at >= p["exit_delay"]:
                self.side = self.rng.choice((-1, 1))
                self.enter("exit")
            elif self.landed_at is None and self.airborne and ground and self.age > 16:
                self.enter("exit")
        elif self.phase == "exit":
            yaw_error = wrap(yaw_error + 180 + self.side * p["exit_angle"])
            pitch_error = -own.pitch
            if abs(yaw_error) > 90:
                forward = 2
            jump = p["exit_jump"] and ground and abs(yaw_error) <= 30
            if (self.age >= 8 and gap >= p["reset_gap"]) or self.age >= 60:
                self.enter("approach")
        elif self.phase == "trade":
            swing = True
            if self.age >= p["trade_ticks"]:
                self.enter("back")
        elif self.phase == "back":
            forward, swing = 2, True
            if gap >= p["back_gap"] or self.age >= 20:
                self.side = self.rng.choice((-1, 1))
                self.enter("exit")

        if p["jump_reset"] and ground and own.hurt_time == 10:
            jump = True
        yaw, pitch = turn(own.yaw, own.pitch, yaw_error, pitch_error, self.yaw_cap)
        attack = 0
        # The external probe used unrounded angles in its gate and rounded them at execution.
        aim_yaw, aim_pitch = yaw, pitch
        if self.yaw_cap == 27:
            aim_yaw = own.yaw + min(YAW, key=lambda v: abs(v * .15 - yaw_error)) * .15
            aim_pitch = max(-90., min(90., own.pitch + min(PITCH, key=lambda v: abs(v * .15 - pitch_error)) * .15))
        if (swing and not block and not own.blocking and self.since_click >= 2 and foe.hurt_time <= 1
                and has_pick(observation, aim_yaw, aim_pitch)):
            attack, self.since_click = 1, 0
            if self.phase == "trade":
                forward = 0
        return DuelAction(MovementInput(forward=forward == 1, back=forward == 2, jump=jump, sprint=True),
                          yaw, pitch, attack_presses=attack,
                          right_click=RightClick(int(block and not own.blocking), block))


class HumanReentryLive:
    """Observation-only retreat, descending re-entry, and block/backstep variant."""

    def __init__(self, seed=0):
        self.side = Random(seed).choice((-1, 1))
        self.phase = "approach"
        self.age = 0
        self.tick = 0
        self.last_tap = -100
        self.left_ground = False

    def enter(self, phase):
        self.phase, self.age = phase, 0
        if phase == "strike":
            self.left_ground = False
        if phase == "exit":
            self.side = -self.side

    def act(self, observation):
        own, other = observation.own, observation.opponent
        dx, _, dz, gap, error, pitch_error = bearing(observation)
        ground = own.movement.on_ground
        vx, vy, vz = own.movement.velocity
        outward = -(vx * dx + vz * dz) / gap if gap else 0.
        self.tick += 1
        self.age += 1
        if self.phase == "exit" and ((self.age >= 6 and gap >= 7.8) or self.age >= 30):
            self.enter("approach")
        if self.phase == "backstep" and (gap >= 4.2 or self.age >= 7):
            self.enter("exit")

        forward, back, jump, use, tap = True, False, False, False, False
        if self.phase == "approach":
            if gap <= 6.0 and ground and abs(error) <= 28:
                jump = True
                self.enter("strike")
            elif gap <= 3.2 and abs(error) <= 30:
                tap = not ground and vy < 0
        elif self.phase == "strike":
            self.left_ground |= not ground
            tap = (not ground and vy < -.04) or (ground and self.left_ground)
            if self.age >= 18:
                self.enter("backstep")
        elif self.phase == "backstep":
            forward, back = False, True
            # Hold S while keeping aim. Release block when a follow-up is available.
            tap = other.hurt_time <= 2
            use = gap <= 3.35 and (self.age <= 2 or (outward > .12 and not tap))
        elif self.phase == "exit":
            error = wrap(error + 180 + 9 * self.side)
            pitch_error = -own.pitch
            forward, back = abs(error) <= 90, abs(error) > 90
            jump = ground and abs(error) <= 24 and gap >= 3.1 and self.age >= 2

        yaw, pitch = turn(own.yaw, own.pitch, error, pitch_error, 90)
        selected = (tap and not use and not own.blocking and self.tick - self.last_tap >= 2
                    and has_pick(observation, yaw, pitch))
        if selected:
            self.last_tap = self.tick
            if self.phase in ("approach", "strike"):
                # Dispatch attack first, then sword use. The next decision holds S.
                self.enter("backstep")
                use = True
        return DuelAction(MovementInput(forward=forward, back=back, jump=jump, sprint=not back),
                          yaw, pitch, attack_presses=int(selected),
                          right_click=RightClick(int(use and not own.blocking), use))


class HumanReentryTimed(HumanReentryLive):
    """Separate specialist that times leap entry from observed closure and descent."""

    def __init__(self, seed=0):
        super().__init__(seed)
        self.last_gap = None
        self.closing = 0.

    def act(self, observation):
        own, foe = observation.own, observation.opponent
        _, _, _, gap, error, pitch_error = bearing(observation)
        ground, vy = own.movement.on_ground, own.movement.velocity[1]
        if self.last_gap is not None:
            self.closing = .55 * self.closing + .45 * (self.last_gap - gap)
        self.last_gap = gap
        self.tick += 1
        self.age += 1

        if self.phase == "exit" and ((self.age >= 7 and gap >= 8.) or self.age >= 30):
            self.enter("approach")
        if self.phase == "backstep" and ((gap >= 4.2 and self.age >= 3) or self.age >= 8):
            self.enter("exit")

        forward, back, jump, block, attack = True, False, False, False, False
        if self.phase == "exit":
            error = wrap(error + 180 + 7 * self.side)
            pitch_error = -own.pitch
            forward = abs(error) < 75
            jump = forward and ground and abs(error) < 24 and self.age >= 2 and gap >= 3.3
        elif self.phase == "approach":
            # A stationary or retreating rival calls for a later takeoff than one rushing in.
            jump_gap = max(4.4, min(8., 3. + 7 * max(.24, self.closing)))
            if ground and own.movement.jump_ticks <= 1 and 3.35 < gap <= jump_gap and abs(error) <= 28:
                jump = True
                self.enter("strike")
            elif gap <= 3.35:
                attack = ground or vy < -.035
        elif self.phase == "strike":
            self.left_ground |= not ground
            attack = (not ground and vy < -.035) or (ground and self.left_ground)
            if self.age >= 15:
                self.enter("approach")
        else:
            forward, back = False, True
            attack = self.age >= 3 and foe.hurt_time <= 2
            block = gap <= 3.65 and not attack

        yaw, pitch = turn(own.yaw, own.pitch, error, pitch_error, 90)
        picked = attack and self.tick - self.last_tap >= 2 and has_pick(observation, yaw, pitch)
        tap = picked and not own.blocking
        if tap:
            self.last_tap = self.tick
            if self.phase in ("approach", "strike"):
                self.enter("backstep")
                # Match the observed ordering. Attack first, then sword use; hold S next tick.
                block = True
        elif self.phase == "backstep" and not picked and gap <= 3.65:
            block = True
        return DuelAction(MovementInput(forward=forward, back=back, jump=jump, sprint=forward),
                          yaw, pitch, attack_presses=int(tap),
                          right_click=RightClick(int(block and not own.blocking), block))
