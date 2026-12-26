import unittest
from dataclasses import replace

from physics.damage import (
    HitKind,
    MeleeAttacker,
    PlayerDamageState,
    Weapon,
    attack_damage,
    classify_hit,
    critical_eligible,
    mitigate_melee_damage,
    resolve_melee_attempt,
    tick_hurt_animation,
    tick_hurt_resistance,
)
from physics.knockback import add_sprint_knockback, encode_velocity_packet, melee_knockback


class DamageTests(unittest.TestCase):
    def test_weapon_damage_includes_players_one_point_base(self):
        for weapon, damage in zip(Weapon, (1, 5, 5, 6, 7, 8)):
            with self.subTest(weapon=weapon):
                self.assertEqual(attack_damage(weapon), damage)
                self.assertEqual(attack_damage(weapon, critical=True), damage * 1.5)

    def test_critical_uses_server_fall_state_and_allows_sprinting(self):
        falling = MeleeAttacker(Weapon.DIAMOND_SWORD, sprinting=True, on_ground=False, fall_distance=0.01)
        result = resolve_melee_attempt(falling, PlayerDamageState())
        self.assertTrue(result.critical_eligible)
        self.assertTrue(result.sprint_bonus)
        self.assertEqual(result.target.health, 8)
        for field in ("on_ground", "on_ladder", "in_water", "blind", "riding"):
            with self.subTest(field=field):
                self.assertFalse(critical_eligible(replace(falling, **{field: True})))
        self.assertFalse(critical_eligible(replace(falling, fall_distance=0)))

    def test_fresh_hit_sets_server_counters_and_base_knockback(self):
        result = resolve_melee_attempt(MeleeAttacker(), PlayerDamageState())
        self.assertTrue(result.accepted)
        self.assertIs(result.kind, HitKind.FRESH)
        self.assertTrue(result.base_knockback)
        self.assertTrue(result.sends_velocity)
        self.assertFalse(result.sprint_bonus)
        self.assertEqual(result.target, PlayerDamageState(19, hurt_resistant_time=20, hurt_time=10, last_damage=1))

    def test_equal_and_weaker_hit_rejected_even_without_hurt_animation(self):
        target = PlayerDamageState(15, hurt_resistant_time=11, hurt_time=0, last_damage=5)
        for weapon in (Weapon.EMPTY_HAND, Weapon.WOOD_SWORD, Weapon.GOLD_SWORD):
            result = resolve_melee_attempt(MeleeAttacker(weapon, sprinting=True), target)
            self.assertIs(result.kind, HitKind.REJECTED)
            self.assertIs(result.target, target)
            self.assertFalse(result.accepted)
            self.assertFalse(result.sends_velocity)

    def test_tenth_resistance_tick_reopens_fresh_hits(self):
        first = resolve_melee_attempt(MeleeAttacker(Weapon.DIAMOND_SWORD), PlayerDamageState()).target
        target = first
        for _ in range(9):
            target = tick_hurt_resistance(tick_hurt_animation(target))
        self.assertEqual((target.hurt_resistant_time, target.hurt_time), (11, 1))
        self.assertIs(classify_hit(target, 1), HitKind.REJECTED)

        target = tick_hurt_resistance(target)
        self.assertEqual((target.hurt_resistant_time, target.hurt_time), (10, 1))
        result = resolve_melee_attempt(MeleeAttacker(), target)
        self.assertIs(result.kind, HitKind.FRESH)
        self.assertEqual((result.target.health, result.target.last_damage), (11, 1))
        self.assertEqual((result.target.hurt_resistant_time, result.target.hurt_time), (20, 10))

    def test_stronger_hits_apply_only_new_delta_without_refresh(self):
        target = PlayerDamageState(15, hurt_resistant_time=19, hurt_time=7, last_damage=5)
        for weapon, expected_delta in ((Weapon.STONE_SWORD, 1), (Weapon.DIAMOND_SWORD, 2)):
            result = resolve_melee_attempt(MeleeAttacker(weapon), target)
            self.assertTrue(result.accepted)
            self.assertIs(result.kind, HitKind.ADDITIONAL)
            self.assertFalse(result.base_knockback)
            self.assertFalse(result.sends_velocity)
            self.assertEqual(result.applied_damage, expected_delta)
            self.assertEqual(result.target, replace(
                target, health=target.health - expected_delta, last_damage=attack_damage(weapon),
            ))
            target = result.target
        self.assertIs(classify_hit(target, 7), HitKind.REJECTED)

    def test_sprint_override_produces_sprint_only_impulse(self):
        attacker = MeleeAttacker(Weapon.DIAMOND_SWORD, sprinting=True)
        target = PlayerDamageState(15, hurt_resistant_time=19, hurt_time=9, last_damage=5)
        result = resolve_melee_attempt(attacker, target)
        self.assertIs(result.kind, HitKind.ADDITIONAL)
        self.assertFalse(result.base_knockback)
        self.assertTrue(result.sprint_bonus)
        self.assertTrue(result.applies_knockback)
        self.assertFalse(result.sends_velocity)
        self.assertEqual(encode_velocity_packet(add_sprint_knockback((0, 0, 0), 0)), (0, 800, 4000))
        fresh = resolve_melee_attempt(attacker, PlayerDamageState())
        self.assertTrue(fresh.base_knockback and fresh.sprint_bonus)
        self.assertEqual(encode_velocity_packet(melee_knockback(
            (0, 0, 0), (0, 0, 2), (0, 0, 0), sprinting=True,
        )), (0, 4000, 7200))

    def test_block_then_armor_applies_to_raw_delta(self):
        target = PlayerDamageState(20, hurt_resistant_time=19, last_damage=5, blocking=True, armor_points=20)
        result = resolve_melee_attempt(MeleeAttacker(Weapon.DIAMOND_SWORD), target)
        self.assertEqual(result.incoming_damage, 8)
        self.assertEqual(result.target.last_damage, 8)
        self.assertEqual(result.applied_damage, float.fromhex("0x1.99999ap-2"))
        self.assertEqual(result.target.health, float.fromhex("0x1.39999ap4"))
        self.assertEqual(mitigate_melee_damage(1, blocking=True, armor_points=0), 1)
        self.assertEqual(mitigate_melee_damage(8, blocking=False, armor_points=20), float.fromhex("0x1.99999ap0"))

    def test_lethal_fresh_and_additional_hit_then_reject_damage(self):
        for time, kind in ((0, HitKind.FRESH), (15, HitKind.ADDITIONAL)):
            with self.subTest(kind=kind):
                attacker = MeleeAttacker(Weapon.IRON_SWORD)
                result = resolve_melee_attempt(attacker, PlayerDamageState(
                    health=2, hurt_resistant_time=time, last_damage=2,
                ))
                self.assertIs(result.kind, kind)
                self.assertEqual(result.target.health, 0)
                self.assertTrue(result.target.dead)
                self.assertEqual(result.sends_velocity, kind is HitKind.FRESH)
                self.assertFalse(resolve_melee_attempt(attacker, result.target).accepted)

    def test_external_rejection_and_counter_floor(self):
        attacker = MeleeAttacker(sprinting=True)
        target = PlayerDamageState()
        result = resolve_melee_attempt(attacker, target, valid_target=False)
        self.assertIs(result.kind, HitKind.REJECTED)
        self.assertIs(result.target, target)
        self.assertFalse(result.sends_velocity)
        self.assertEqual(tick_hurt_resistance(tick_hurt_animation(target)), target)


if __name__ == "__main__":
    unittest.main()
