"""Separate Survival client melee input from server admission in Minecraft 1.8.9."""

from dataclasses import dataclass
from typing import Optional, Tuple

from physics._math import Vec3
from physics.targeting import MouseOver, PickKind, squared_distance


@dataclass(frozen=True)
class AttackTick:
    miss_counter: int
    attempts: Tuple[int, ...]
    swing_calls: int


def step_attack_input(
    miss_counter: int,
    mouse_over: MouseOver,
    *,
    queued_presses: int,
    held: bool,
    using_item: bool = False,
    focused: bool = True,
) -> AttackTick:
    """Drain this tick's already-queued presses in the Survival combat input phase."""
    if queued_presses < 0 or miss_counter < 0:
        raise ValueError("attack counters must be nonnegative")
    counter = max(0, miss_counter - 1)
    swings = queued_presses if not using_item and counter == 0 else 0
    attempts: Tuple[int, ...] = ()
    if swings:
        if mouse_over.kind is PickKind.ENTITY:
            if mouse_over.target_id is None:
                raise ValueError("an entity pick must have a target ID")
            attempts = (mouse_over.target_id,) * swings
        elif mouse_over.kind is PickKind.MISS:
            counter = 10
            swings = 1
    if not (held and focused):
        counter = 0
    return AttackTick(counter, attempts, swings)


@dataclass(frozen=True)
class ServerPlayer:
    entity_id: int
    feet: Vec3


def admits_player_attack(
    requested_id: int,
    attacker: ServerPlayer,
    target: Optional[ServerPlayer],
    *,
    visible: bool,
    pvp_allowed: bool = True,
    target_protected: bool = False,
    attacker_spectating: bool = False,
) -> bool:
    """Check server melee admission before damage and hurt resistance.

    The caller supplies the entity resolved in the attacker's world and the
    authoritative eye-to-eye visibility result. Protection covers respawn
    immunity and invulnerable targets, and PvP permission includes teams.
    """
    return (
        target is not None
        and target.entity_id == requested_id
        and target.entity_id != attacker.entity_id
        and squared_distance(attacker.feet, target.feet) < (36.0 if visible else 9.0)
        and pvp_allowed
        and not target_protected
        and not attacker_spectating
    )
