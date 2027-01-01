"""Versioned experimental client-visible combat contract. Legacy decoders stay separate."""

from collections import deque
from dataclasses import asdict, dataclass, replace
import json
from math import atan2, cos, isfinite, pi, sin, sqrt

from learning.bedwars_space import RIGHT_BUTTON, _visible_equipment
from learning.curriculum_env import PITCH, YAW
from physics._math import float32
from physics.duel import DuelAction
from physics.equipment import ArmorMaterial
from physics.damage import Weapon
from physics.movement import MovementInput

SCHEMA = "flat-bedwars-v2"
SECOND_NS = 1_000_000_000
YAW_COUNTS = tuple(sorted(set(YAW) | {0, *(sign * count for sign in (-1, 1) for count in
                                         (1, 2, 4, 48, 120, 300, 433, 600, 900, 1200))}))
PITCH_COUNTS = tuple(sorted(set(PITCH) | {0, *(sign * count for sign in (-1, 1) for count in
                                             (1, 2, 4, 48, 120, 180, 300, 450, 600))}))
ACTION_FIELDS = ("yaw_counts", "pitch_counts", "forward_back", "strafe", "jump", "sprint",
                 "attack_presses", "sneak", "right_button")
PLANAR = ("left", "up", "forward")
SPATIAL_FIELDS = ("horizontal_range_div4", *(f"relative_{axis}" for axis in PLANAR),
                  *(f"own_motion_{axis}" for axis in PLANAR), *(f"remote_delta_{axis}" for axis in PLANAR),
                  "bearing_sin", "bearing_cos", "body_yaw_sin", "body_yaw_cos", "head_yaw_sin", "head_yaw_cos")


@dataclass(frozen=True)
class CombatSpec:
    max_attack_presses: int = 3
    clicks_per_second: int | None = 30
    history: int = 20

    def __post_init__(self):
        if type(self.max_attack_presses) is not int or not 1 <= self.max_attack_presses <= 3:
            raise ValueError("supported attack maxima are 1, 2 and 3")
        if self.clicks_per_second is not None and (type(self.clicks_per_second) is not int or
                                                  self.clicks_per_second < 1):
            raise ValueError("CPS must be positive or disabled")
        if type(self.history) is not int or not 0 <= self.history <= 40:
            raise ValueError("history must contain 0 to 40 prior decisions")

    @property
    def sizes(self):
        return (len(YAW_COUNTS), len(PITCH_COUNTS), 3, 3, 2, 2, self.max_attack_presses + 1, 2, 4)

    def check_training(self, *, allow_multi_tap=False):
        if self.max_attack_presses != 1 and not allow_multi_tap:
            raise ValueError("multi-tap v2 training awaits sustained localhost cadence validation")

    def manifest(self):
        return dict(schema=SCHEMA, config=asdict(self), action_fields=ACTION_FIELDS, head_sizes=self.sizes,
                    yaw_counts=YAW_COUNTS, pitch_counts=PITCH_COUNTS, degrees_per_count=.15,
                    current_fields=CURRENT_FIELDS, history_fields=HISTORY_FIELDS, features=self.features,
                    category_order={"forward_back": ("neutral", "forward", "back"),
                                    "strafe": ("neutral", "right", "left"),
                                    "right_button": ("release", "hold", "press_and_hold", "press_and_release")},
                    layout="current_then_prior_decisions_newest_first")

    @classmethod
    def from_manifest(cls, manifest):
        if manifest.get("schema") != SCHEMA:
            raise ValueError("unsupported combat schema version")
        spec = cls(**manifest["config"])
        if json.dumps(spec.manifest(), sort_keys=True) != json.dumps(manifest, sort_keys=True):
            raise ValueError("combat manifest does not match this schema implementation")
        return spec

    @property
    def features(self):
        return len(CURRENT_FIELDS) + self.history * len(HISTORY_FIELDS)


def decode(spec, observation, choices):
    if len(choices) != len(spec.sizes) or any(type(x) is not int or not 0 <= x < n
                                              for x, n in zip(choices, spec.sizes, strict=True)):
        raise ValueError("action does not match flat-bedwars-v2")
    yaw, pitch, fore, strafe, jump, sprint, attack, sneak, use = choices
    own = observation.own
    return DuelAction(MovementInput(forward=fore == 1, back=fore == 2, left=strafe == 2, right=strafe == 1,
                                    jump=bool(jump), sprint=bool(sprint), sneak=bool(sneak)),
                      float32(own.yaw + YAW_COUNTS[yaw] * .15),
                      max(-90., min(90., float32(own.pitch + PITCH_COUNTS[pitch] * .15))),
                      attack_presses=attack, right_click=RIGHT_BUTTON[use])


class ClickBudget:
    """One player's queued downs in the half-open rolling wall-time window."""

    def __init__(self, spec):
        self.limit = spec.clicks_per_second
        self._times = deque()
        self._last = -1

    def at(self, now):
        if type(now) is not int or now < 0 or now < self._last:
            raise ValueError("click budget requires a nondecreasing monotonic timestamp")
        self._last = now
        if self.limit is None:
            return None, 0.
        while self._times and now - self._times[0] >= SECOND_NS:
            self._times.popleft()
        return self.limit - len(self._times), ((SECOND_NS - (now - self._times[0])) / SECOND_NS
                                               if self._times else 0.)

    def spend(self, now, count):
        remaining, _ = self.at(now)
        if type(count) is not int or count < 0 or (remaining is not None and count > remaining):
            raise ValueError("invalid or over-budget attack count; apply legal mask before sampling")
        if remaining is not None:
            self._times.extend([now] * count)

    def limit_taps(self, now, action):
        """Apply a rolling budget to a scripted or legacy tap-only controller."""
        if action.attack_held:
            raise ValueError("capped reference controllers must dispatch taps")
        remaining, _ = self.at(now)
        ceiling = 3 if remaining is None else min(3, remaining)
        count = min(action.attack_presses, ceiling)
        self.spend(now, count)
        return replace(action, attack_presses=count) if count != action.attack_presses else action


def relative_features(data):
    """Portable 12-double input row, relative pose and sample motion in client coordinates."""
    dx, dy, dz, vx, vy, vz, mx, my, mz, yaw, body, head = data
    angle = yaw * (pi / 180.)
    s, c = sin(angle), cos(angle)
    distance = sqrt(dx * dx + dz * dz)
    bearing_sin, bearing_cos = ((-dx * c - dz * s) / distance, (dz * c - dx * s) / distance) if distance else (0., 1.)
    body, head = (body - yaw) * (pi / 180.), (head - yaw) * (pi / 180.)
    return (distance / 4, (dx * c + dz * s) / 4, dy / 2, (dz * c - dx * s) / 4,
            vx * c + vz * s, vy, vz * c - vx * s, mx * c + mz * s, my, mz * c - mx * s,
            bearing_sin, bearing_cos, sin(body), cos(body), sin(head), cos(head))


def _equipment_fields(role):
    materials = ("empty", *(x.value for x in ArmorMaterial))
    return (f"{role}_armor_known", *(f"{role}_held_{w.value}" for w in Weapon),
            *(f"{role}_{slot}_{m}" for slot in ("helmet", "chest", "legs", "boots") for m in materials))


CURRENT_FIELDS = (*SPATIAL_FIELDS, "remote_delta_valid", "head_yaw_known", "own_pitch_div90",
                  "remote_pitch_div90", "aim_pitch_error_div90", "own_health_div20", "own_hurt_div10",
                  "remote_hurt_div10", "own_ground", "remote_ground", "own_sprint", "remote_sprint",
                  "own_sneak", "remote_sneak", "own_block", "remote_block", "jump_cooldown_div10",
                  "ground_jump_if_pressed", "own_fall_blocks", "own_fall_known",
                  "own_miss_div10", "use_retry_div4", "remote_swing_active", "remote_swing_frame_div6",
                  "remote_swing_events", "remote_swing_seen", "remote_swing_age_s",
                  "damage_since_previous_div20", "damage_seen", "damage_age_s", "velocity_events",
                  "velocity_seen", "velocity_age_s", "velocity_wire_x", "velocity_wire_y", "velocity_wire_z",
                  "pose_seen", "pose_age_s", "local_rtt_known", "local_rtt_s", "remote_rtt_known",
                  "remote_rtt_s", "click_budget_active", "click_budget_left", "click_budget_refill_s",
                  "click_budget_limit", "attack_cap", *_equipment_fields("own"), *_equipment_fields("remote"))
HIST_CURRENT = ("horizontal_range_div4", "relative_left", "relative_up", "relative_forward",
                "bearing_sin", "bearing_cos", "aim_pitch_error_div90", "own_ground", "remote_ground",
                "own_sprint", "own_block", "remote_block", "remote_swing_events",
                "damage_since_previous_div20", "velocity_events", "velocity_wire_x", "velocity_wire_y",
                "velocity_wire_z", "own_fall_blocks", "own_hurt_div10", "remote_hurt_div10")
HIST_INDICES = tuple(CURRENT_FIELDS.index(k) for k in HIST_CURRENT)
HISTORY_FIELDS = ("valid", "age_s", *HIST_CURRENT, "yaw_delta_div180", "pitch_delta_div90",
                  "travel", "strafe", "jump", "sprint", "attack_count", "sneak", "right_press", "right_held")


def _known(value):
    return float(value is not None), 0. if value is None else value


def _age(now, stamp):
    return _known(None if stamp is None else (now - stamp) / SECOND_NS)


@dataclass(frozen=True)
class DecisionObservation:
    values: tuple[float, ...]
    attack_mask: tuple[bool, ...]


class CombatInput:
    """One player in one episode. Call observe then apply exactly once per decision."""

    def __init__(self, spec=CombatSpec(), *, spatial=relative_features):
        self.spec, self.spatial = spec, spatial
        self.budget = ClickBudget(spec)
        self.history = deque(maxlen=spec.history)
        self.prior = None
        self.pending = None
        self.event_totals = (0, 0., 0)

    def observe(self, observation, feedback, *, latency_ms=(None, None)):
        if self.pending is not None:
            raise ValueError("previous decision has not been applied")
        if len(latency_ms) != 2 or any(x is not None and (not isfinite(x) or x < 0) for x in latency_ms):
            raise ValueError("latency estimates must be nonnegative finite milliseconds or unknown")
        now = feedback.time_ns
        remaining, refill = self.budget.at(now)
        own, remote = observation.own, observation.opponent
        m = own.movement
        dx, dy, dz = (b - a for a, b in zip(m.position, remote.feet, strict=True))
        remote_delta = ((0., 0., 0.) if self.prior is None else
                        tuple(b - a for a, b in zip(self.prior, remote.feet, strict=True)))
        yaw_head = own.yaw if remote.head_yaw is None else remote.head_yaw
        pose = self.spatial((dx, dy, dz, *m.velocity, *remote_delta, own.yaw, remote.yaw, yaw_head))
        eye = m.position[1] + m.eye_height
        aim_y = min(max(eye, remote.feet[1] + .4), remote.feet[1] + 1.5)
        aim = -atan2(aim_y - eye, pose[0] * 4) * (180. / pi) - own.pitch
        sw, dmg, kb = self.event_totals
        current = (*pose, float(self.prior is not None), float(remote.head_yaw is not None), own.pitch / 90,
                   remote.pitch / 90, aim / 90, own.health / 20, own.hurt_time / 10, remote.hurt_time / 10,
                   float(m.on_ground), float(remote.on_ground), float(m.sprinting), float(remote.sprinting),
                   float(m.sneaking), float(remote.sneaking), float(own.blocking), float(remote.blocking),
                   m.jump_ticks / 10, float(m.on_ground and m.jump_ticks <= 1),
                   feedback.fall_distance or 0., float(feedback.fall_distance is not None), own.miss_counter / 10,
                   own.right_click_delay / 4, float(feedback.swing_frame is not None),
                   0. if feedback.swing_frame is None else feedback.swing_frame / 6,
                   float(feedback.swing_total - sw), *_age(now, feedback.swing_at),
                   (feedback.damage_total - dmg) / 20, *_age(now, feedback.damage_at),
                   float(feedback.velocity_total - kb), *_age(now, feedback.velocity_at),
                   *feedback.velocity, *_age(now, feedback.pose_at),
                   *(y for x in latency_ms for y in _known(None if x is None else x / 1000)),
                   float(remaining is not None), float(remaining or 0), refill,
                   float(self.spec.clicks_per_second or 0), float(self.spec.max_attack_presses),
                   *_visible_equipment(own.weapon, own.armor), *_visible_equipment(remote.weapon, remote.armor))
        attack_mask = tuple(remaining is None or i <= remaining for i in range(self.spec.max_attack_presses + 1))
        previous = (*(x for stamp, row in self.history for x in (1., (now - stamp) / SECOND_NS, *row)),
                    *((0.,) * ((self.spec.history - len(self.history)) * len(HISTORY_FIELDS))))
        self.prior = remote.feet
        self.event_totals = feedback.swing_total, feedback.damage_total, feedback.velocity_total
        self.pending = observation, now, current, attack_mask
        return DecisionObservation((*current, *previous), attack_mask)

    def apply(self, choices):
        if self.pending is None:
            raise ValueError("observe before applying a decision")
        obs, now, current, mask = self.pending
        action = decode(self.spec, obs, choices)
        if not mask[action.attack_presses]:
            raise ValueError("attack count is masked by the rolling CPS budget")
        self.budget.spend(now, action.attack_presses)
        if self.spec.history:
            yaw, pitch, fore, side, jump, sprint, attack, sneak, right = choices
            self.history.appendleft((now, (*(current[i] for i in HIST_INDICES), YAW_COUNTS[yaw] / 1200,
                                           (action.pitch - obs.own.pitch) / 90, (0, 1, -1)[fore], (0, 1, -1)[side],
                                           jump, sprint, attack, sneak, RIGHT_BUTTON[right].presses,
                                           int(RIGHT_BUTTON[right].held))))
        self.pending = None
        return action


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Print the versioned combat schema manifest.")
    parser.add_argument("--history", type=int, default=20)
    parser.add_argument("--attacks", type=int, default=3)
    budget = parser.add_mutually_exclusive_group()
    budget.add_argument("--cps", type=int, default=30)
    budget.add_argument("--no-cps-limit", action="store_true")
    args = parser.parse_args()
    spec = CombatSpec(args.attacks, None if args.no_cps_limit else args.cps, args.history)
    print(json.dumps(spec.manifest(), indent=2))


if __name__ == "__main__":
    main()
