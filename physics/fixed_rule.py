"""Client-visible fixed-rule sparring opponent for flat-ground duels."""

from dataclasses import replace

from physics.duel import TargetingYaw
from physics.geometry import player_bounds
from physics.scripted import ScriptedOpponent
from physics.targeting import ClientTarget, ClientView, PickKind, pick_player


def has_pick(observation, yaw, pitch, *, floor_height=4):
    target = ClientTarget(1, player_bounds(observation.opponent.feet))
    view = ClientView(observation.own.movement.position, yaw, pitch, observation.own.movement.eye_height)
    return pick_player(view, target, floor_height=floor_height).kind is PickKind.ENTITY


class FixedRuleOpponent:
    """Medium's turn/strafe, with independent pursuit, taps and jump reset."""

    def __init__(self, seed=0, *, targeting=TargetingYaw.BODY, floor_height=4,
                 force_forward=True, jump_reset=True, tap_rule="geometry"):
        self._steering = ScriptedOpponent("Medium", seed=seed)
        self.targeting = targeting
        self.floor_height = floor_height
        self.force_forward = force_forward
        self.jump_reset = jump_reset
        if tap_rule not in ("geometry", "wait_visible", "medium"):
            raise ValueError(f"unknown tap rule {tap_rule!r}")
        self.tap_rule = tap_rule

    def act(self, observation):
        reference = self._steering.act(observation)
        own = observation.own
        if self.tap_rule == "medium":
            tap = reference.attack_presses
        else:
            yaw = reference.yaw
            if self.targeting is TargetingYaw.HEAD and own.head_yaw is not None:
                yaw = own.head_yaw
            tap = (self.tap_rule != "wait_visible" or observation.opponent.hurt_time <= 1) and has_pick(
                observation, yaw, reference.pitch, floor_height=self.floor_height)
        movement = replace(reference.movement, forward=self.force_forward or reference.movement.forward,
                           jump=self.jump_reset and own.movement.on_ground and own.hurt_time >= 8)
        return replace(reference, movement=movement, attack_presses=int(tap))
