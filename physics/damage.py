"""Server-side vanilla 1.8.9 Survival player melee damage."""

from dataclasses import dataclass, replace
from enum import Enum
from math import ceil
from typing import Callable, Optional

from physics._math import float32
from physics.combat_rules import CombatRules, VANILLA


class Weapon(Enum):
    EMPTY_HAND = "empty_hand"
    WOOD_SWORD = "wood_sword"
    GOLD_SWORD = "gold_sword"
    STONE_SWORD = "stone_sword"
    IRON_SWORD = "iron_sword"
    DIAMOND_SWORD = "diamond_sword"


@dataclass(frozen=True)
class MeleeAttacker:
    """Equipment and server state when the attempt reaches damage calculation."""

    weapon: Weapon = Weapon.EMPTY_HAND
    sprinting: bool = False
    fall_distance: float = 0.0
    on_ground: bool = True
    on_ladder: bool = False
    in_water: bool = False
    blind: bool = False
    riding: bool = False
    attack_attribute: Optional[float] = None
    sharpness: int = 0


@dataclass(frozen=True)
class PlayerDamageState:
    """Health in hit points (two per heart), with server counters in ticks."""

    health: float = 20.0
    max_health: float = 20.0
    hurt_resistant_time: int = 0
    max_hurt_resistant_time: int = 20
    hurt_time: int = 0
    last_damage: float = 0.0
    armor_points: int = 0
    blocking: bool = False
    protection_epf: int = 0

    def __post_init__(self):
        if type(self.protection_epf) is not int or self.protection_epf < 0:
            raise ValueError("expected nonnegative raw Protection EPF")

    @property
    def dead(self) -> bool:
        return self.health <= 0.0


class HitKind(Enum):
    REJECTED = "rejected"
    ADDITIONAL = "additional"
    FRESH = "fresh"


@dataclass(frozen=True)
class MeleeResult:
    target: PlayerDamageState
    kind: HitKind
    incoming_damage: float = 0.0
    applied_damage: float = 0.0
    critical_eligible: bool = False
    sprint_bonus: bool = False

    @property
    def accepted(self) -> bool:
        return self.kind is not HitKind.REJECTED

    @property
    def base_knockback(self) -> bool:
        return self.kind is HitKind.FRESH

    @property
    def applies_knockback(self) -> bool:
        return self.base_knockback or self.sprint_bonus

    @property
    def sends_velocity(self) -> bool:
        """A fresh hit sets velocityChanged for an ordinary player target."""
        return self.base_knockback


def critical_eligible(attacker: MeleeAttacker) -> bool:
    """Check the critical predicate for a player attacking another player."""
    return (
        float32(attacker.fall_distance) > 0.0
        and not attacker.on_ground
        and not attacker.on_ladder
        and not attacker.in_water
        and not attacker.blind
        and not attacker.riding
    )


def attack_damage(weapon: Weapon, *, critical: bool = False) -> float:
    """Return unmitigated damage sent to the target's damage handler."""
    base = _WEAPON_DAMAGE[weapon]
    return float32(base * 1.5) if critical else base


_WEAPON_DAMAGE = {
    Weapon.EMPTY_HAND: 1.0,
    Weapon.WOOD_SWORD: 5.0,
    Weapon.GOLD_SWORD: 5.0,
    Weapon.STONE_SWORD: 6.0,
    Weapon.IRON_SWORD: 7.0,
    Weapon.DIAMOND_SWORD: 8.0,
}


def classify_hit(target: PlayerDamageState, incoming_damage: float, *, rules: CombatRules = VANILLA) -> HitKind:
    """Classify raw damage against the live target's resistance window."""
    incoming_damage = float32(incoming_damage)
    if target.dead or incoming_damage <= 0.0:
        return HitKind.REJECTED
    threshold = (max(0, target.max_hurt_resistant_time - rules.immunity_ticks) if rules.immunity_ticks
                 else target.max_hurt_resistant_time / 2)
    if target.hurt_resistant_time > threshold:
        if incoming_damage <= float32(target.last_damage):
            return HitKind.REJECTED
        return HitKind.ADDITIONAL
    return HitKind.FRESH


def mitigate_melee_damage(damage: float, *, blocking: bool, armor_points: int) -> float:
    """Apply active sword blocking, then ordinary unenchanted armor."""
    damage = float32(damage)
    if blocking and damage > 0.0:
        damage = float32(float32(1.0 + damage) * 0.5)
    return float32(float32(damage * (25 - armor_points)) / 25.0)


class ProtectionRandom:
    """The Java bounded-int distribution on a separate per-arena stream."""

    def __init__(self, seed: int):
        self.state = (seed ^ 0x5DEECE66D ^ 0xE9F1B5) & ((1 << 48) - 1)

    def below(self, bound: int) -> int:
        while True:
            self.state = (self.state * 0x5DEECE66D + 11) & ((1 << 48) - 1)
            draw = self.state >> 17
            if bound & (bound - 1) == 0:
                return (bound * draw) >> 31
            if draw < (1 << 31) - ((1 << 31) % bound):
                return draw % bound


def mitigate_protection(damage: float, raw_epf: int, draw: Optional[Callable[[int], int]]) -> float:
    if not raw_epf or not damage:
        return damage
    if draw is None:
        raise ValueError("enchanted armor requires an explicit Protection RNG")
    epf = min(25, raw_epf)
    rolled = min(20, (epf + 1) // 2 + draw(epf // 2 + 1))
    return float32(float32(damage * (25 - rolled)) / 25.)


def resolve_melee_attempt(
    attacker: MeleeAttacker,
    target: PlayerDamageState,
    *,
    valid_target: bool = True,
    rules: CombatRules = VANILLA,
    protection_draw: Optional[Callable[[int], int]] = None,
) -> MeleeResult:
    """Resolve a single attempt, without advancing either timer.

    The caller supplies whether the attempt passed targeting and server PvP
    admission checks. Target health, last damage and counters are server state.
    The sprint flag is sampled before the hit. An accepted sprint hit consumes
    that sprint, even if it only applied additional damage.
    """
    if not valid_target:
        return MeleeResult(target, HitKind.REJECTED)

    critical = critical_eligible(attacker)
    base = attack_damage(attacker.weapon) if attacker.attack_attribute is None else float32(attacker.attack_attribute)
    incoming = float32(base * 1.5) if critical else base
    # EntityPlayer adds the enchantment modifier after multiplying the base for a crit.
    incoming = float32(incoming + float32(attacker.sharpness * 1.25))
    kind = classify_hit(target, incoming, rules=rules)
    if kind is HitKind.REJECTED:
        return MeleeResult(target, kind, incoming, critical_eligible=critical)

    damage = incoming
    if kind is HitKind.ADDITIONAL:
        damage = float32(incoming - float32(target.last_damage))
    applied = mitigate_melee_damage(damage, blocking=target.blocking, armor_points=target.armor_points)
    applied = mitigate_protection(applied, target.protection_epf, protection_draw)
    health = max(0.0, min(float32(target.max_health), float32(float32(target.health) - applied)))
    updated = replace(target, health=health, last_damage=incoming)
    if kind is HitKind.FRESH:
        updated = replace(updated, hurt_resistant_time=target.max_hurt_resistant_time, hurt_time=10)
    return MeleeResult(updated, kind, incoming, applied, critical, attacker.sprinting)


@dataclass(frozen=True)
class FallResult:
    target: PlayerDamageState
    kind: HitKind
    incoming_damage: float
    applied_damage: float = 0.

    @property
    def accepted(self) -> bool:
        return self.kind is not HitKind.REJECTED

def resolve_fall_landing(target: PlayerDamageState, fall_distance: float, *,
                         protection_draw: Optional[Callable[[int], int]] = None) -> FallResult:
    """Ordinary solid block landing in Survival, with general Protection only."""
    incoming = max(0, ceil(float32(float32(fall_distance) - 3.0)))
    kind = classify_hit(target, incoming)
    if kind is HitKind.REJECTED:
        return FallResult(target, kind, incoming)
    applied = float32(incoming - float32(target.last_damage)) if kind is HitKind.ADDITIONAL else float(incoming)
    applied = mitigate_protection(applied, target.protection_epf, protection_draw)
    updated = replace(target, health=max(0., float32(float32(target.health) - applied)), last_damage=float(incoming))
    if kind is HitKind.FRESH:
        updated = replace(updated, hurt_resistant_time=target.max_hurt_resistant_time, hurt_time=10)
    return FallResult(updated, kind, incoming, applied)


def tick_hurt_resistance(target: PlayerDamageState) -> PlayerDamageState:
    """Advance the authoritative resistance counter once at the server tick."""
    return replace(target, hurt_resistant_time=max(0, target.hurt_resistant_time - 1))


def tick_hurt_animation(target: PlayerDamageState) -> PlayerDamageState:
    """Advance hurtTime at the player entity base update."""
    return replace(target, hurt_time=max(0, target.hurt_time - 1))
