"""Opt-in flat-ground inputs and observations for the expanded policy."""

from dataclasses import replace

from learning.curriculum_env import FEATURES, HEAD_NAMES, HEADS, IDLE, Features, controls
from physics.damage import Weapon
from physics.equipment import ArmorMaterial
from physics.item_use import RightClick

SCHEMA = "flat-bedwars-v1"
ACTION_NAMES = (*HEAD_NAMES, "sneak", "right_click")
RIGHT_BUTTON = (RightClick(), RightClick(held=True), RightClick(1, True), RightClick(1))
IDLE_ACTION = (*IDLE, 0, 0)
_WEAPONS = tuple(Weapon)
_MATERIALS = (None, *ArmorMaterial)
OBSERVATION_SIZE = FEATURES + 2 * (1 + len(_WEAPONS) + 4 * len(_MATERIALS) + 2) + 3


def head_sizes(max_attack_presses=1):
    if type(max_attack_presses) is not int or max_attack_presses < 1:
        raise ValueError("attack cadence requires a positive maximum presses per tick")
    return (*HEADS[:-1], max_attack_presses + 1, 2, len(RIGHT_BUTTON))


def decode(observation, choices, *, max_attack_presses=1):
    sizes = head_sizes(max_attack_presses)
    if len(choices) != len(sizes) or any(type(value) is not int or not 0 <= value < size
                                         for value, size in zip(choices, sizes)):
        raise ValueError("choices do not match the expanded input schema")
    sneak, use = choices[-2:]
    action = controls(observation, choices[:-2])
    return replace(action, movement=replace(action.movement, sneak=bool(sneak)), right_click=RIGHT_BUTTON[use])


def _visible_equipment(weapon, armor):
    # Unknown armor is distinct from four known empty slots.
    return (float(armor is not None), *(float(weapon is value) for value in _WEAPONS),
            *(float(armor is not None and piece is value)
              for piece in (armor.slots if armor is not None else (None,) * 4) for value in _MATERIALS))


class BedwarsFeatures:
    """Encode only client state, the applied remote view and the last chosen controls."""

    def __init__(self):
        self.base = Features()
        self.record(IDLE_ACTION)

    def record(self, choices):
        # The legacy feature records whether any tap was requested.
        self.base.last_action = (*choices[:6], int(choices[6] != 0))
        self.recent = float(choices[6]), float(choices[7]), choices[8] / 3

    def encode(self, observation):
        own, other = observation.own, observation.opponent
        return (*self.base.encode(observation),
                *_visible_equipment(own.weapon, own.armor), float(own.movement.sneaking), float(own.blocking),
                *_visible_equipment(other.weapon, other.armor), float(other.sneaking), float(other.blocking),
                *self.recent)
