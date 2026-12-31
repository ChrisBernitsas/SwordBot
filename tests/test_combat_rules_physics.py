import unittest
from dataclasses import replace

from physics.combat_rules import REPORTED_HYPOTHESIS, VANILLA, CombatRules
from physics.damage import HitKind, PlayerDamageState, classify_hit
from physics.knockback import melee_knockback


class CombatRulesTest(unittest.TestCase):
    def test_retention_changes_the_slope_and_not_stationary_horizontal(self):
        origin, target = (0., 4., 0.), (1., 4., 0.)
        for initial_x in (-.22, 0., .22):
            before = (initial_x, .03, .04)
            stock = melee_knockback(origin, target, before, sprinting=True)
            alt = melee_knockback(origin, target, before, sprinting=True, rules=REPORTED_HYPOTHESIS)
            self.assertAlmostEqual(alt[0] - stock[0], initial_x / 2)
            self.assertAlmostEqual(alt[1] - stock[1], -.03)
            self.assertAlmostEqual(alt[2] - stock[2], before[2] / 2)

    def test_vertical_divisor_and_cap_apply_before_sprint_bonus(self):
        rules = replace(VANILLA, vertical=.2, vertical_divisor=4., vertical_limit=.3, sprint_vertical=.06)
        args = ((0., 4., 0.), (1., 4., 0.))
        self.assertAlmostEqual(melee_knockback(*args, (0., -.4, 0.), rules=rules, sprinting=True)[1], .16)
        self.assertAlmostEqual(melee_knockback(*args, (0., .8, 0.), rules=rules, sprinting=True)[1], .36)

    def test_exact_nine_and_ten_counter_boundaries(self):
        for elapsed, vanilla, alternative in ((8, HitKind.REJECTED, HitKind.REJECTED),
                                               (9, HitKind.REJECTED, HitKind.FRESH),
                                               (10, HitKind.FRESH, HitKind.FRESH)):
            target = PlayerDamageState(hurt_resistant_time=20-elapsed, last_damage=5)
            self.assertEqual(classify_hit(target, 5.), vanilla)
            self.assertEqual(classify_hit(target, 5., rules=REPORTED_HYPOTHESIS), alternative)
            expected = HitKind.ADDITIONAL if alternative is HitKind.REJECTED else HitKind.FRESH
            self.assertEqual(classify_hit(target, 7., rules=REPORTED_HYPOTHESIS), expected)

    def test_invalid_values_fail_before_creating_an_arena(self):
        for kw in (dict(vertical=float("nan")), dict(horizontal_divisor=0), dict(immunity_ticks=2.5)):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                CombatRules(**kw)
