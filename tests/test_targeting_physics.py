import math
import unittest

from physics.attack import AttackTick, ServerPlayer, admits_player_attack, step_attack_input
from physics.damage import HitKind, MeleeAttacker, PlayerDamageState, Weapon, resolve_melee_attempt
from physics.targeting import (
    Bounds,
    ClientTarget,
    ClientView,
    MouseOver,
    PickKind,
    intersect_segment,
    look_vector,
    pick_player,
    player_bounds,
)


class TargetingTests(unittest.TestCase):
    def setUp(self):
        self.view = ClientView((0, 4, 0), head_yaw=0, pitch=0)

    def pick(self, feet, view=None, *, pickable=True):
        target = ClientTarget(7, player_bounds(feet), pickable)
        return pick_player(view or self.view, target, floor_height=4)

    def test_player_box_uses_float_dimensions_and_feet_origin(self):
        box = player_bounds((2, 4, 5))
        self.assertEqual(box.minimum, (1.699999988079071, 4, 4.699999988079071))
        self.assertEqual(box.maximum, (2.300000011920929, 5.799999952316284, 5.300000011920929))
        self.assertEqual(self.view.eyes, (0, 5.620000004768372, 0))

    def test_look_vector_matches_mapped_java_at_noncardinal_angles(self):
        self.assertEqual(look_vector(-214.04359019657488, 65.37634643857265), (
            -0.23320984840393066, -0.9090481996536255, -0.3452129364013672,
        ))
        self.assertAlmostEqual(look_vector(0, 0)[2], 1)
        self.assertAlmostEqual(look_vector(90, 0)[0], -1)
        self.assertAlmostEqual(look_vector(0, -90)[1], 1)

    def test_intercept_at_corner_exit_from_inside_and_miss(self):
        box = Bounds((0, 0, 0), (1, 1, 1))
        self.assertEqual(intersect_segment(box, (-1, 0, 0), (0, 0, 0)), (0, 0, 0))
        self.assertEqual(intersect_segment(box, (0.5, 0.5, 0.5), (2, 0.5, 0.5)), (1, 0.5, 0.5))
        self.assertIsNone(intersect_segment(box, (-1, 0.5, -0.01), (2, 0.5, -0.01)))
        self.assertIsNone(intersect_segment(box, (-0.0001, 0.5, 0.5), (0.0001, 0.5, 0.5)))

    def test_client_reach_boundary_and_collision_border(self):
        exact_feet_z = 3.400000013411045
        exact = self.pick((0, 4, exact_feet_z))
        self.assertEqual(exact.target_id, 7)
        self.assertEqual(math.dist(self.view.eyes, exact.point), 3.0)
        self.assertIs(self.pick((0, 4, exact_feet_z + 1e-8)).kind, PickKind.MISS)
        self.assertIs(self.pick((0.38, 4, 2)).kind, PickKind.ENTITY)
        self.assertIs(self.pick((0.41, 4, 2)).kind, PickKind.MISS)
        self.assertIs(self.pick((0, 4, 2), pickable=False).kind, PickKind.MISS)

    def test_moving_and_elevated_targets_are_sampled_at_pick_time(self):
        self.assertIs(self.pick((0.45, 4, 2)).kind, PickKind.MISS)
        self.assertIs(self.pick((0.35, 4, 2)).kind, PickKind.ENTITY)
        self.assertIs(self.pick((0, 5.8, 2)).kind, PickKind.MISS)
        looking_up = ClientView(self.view.feet, head_yaw=0, pitch=-15)
        self.assertIs(self.pick((0, 5.8, 2), looking_up).kind, PickKind.ENTITY)

    def test_floor_and_origin_inside_box(self):
        down = ClientView(self.view.feet, head_yaw=0, pitch=90)
        floor = self.pick((0, 4, 2), down)
        self.assertIs(floor.kind, PickKind.BLOCK)
        self.assertEqual(floor.point, (0.0, 4.0, 0.0))
        self.assertIs(self.pick((0, 4, 0)).kind, PickKind.ENTITY)

    def test_last_air_cell_can_win_exact_distance_tie(self):
        # Vanilla retains the boundary of the last air cell on a tie.
        view = ClientView((0, 4, 0.0), head_yaw=0, pitch=0)
        baseline = pick_player(view, None, floor_height=4)
        self.assertEqual(baseline.point[2], 4)
        tie = ClientTarget(7, player_bounds((0, 4, 4.400000013411045)))
        self.assertEqual(pick_player(view, tie, floor_height=4), baseline)


class AttackTests(unittest.TestCase):
    def setUp(self):
        self.pick = MouseOver(PickKind.ENTITY, target_id=7)
        self.attacker = ServerPlayer(1, (0, 4, 0))

    def test_press_queue_miss_suppresses_remaining_and_released_resets_after_drain(self):
        miss = MouseOver(PickKind.MISS)
        self.assertEqual(step_attack_input(0, miss, queued_presses=3, held=True), AttackTick(10, (), 1))
        self.assertEqual(step_attack_input(0, miss, queued_presses=3, held=False), AttackTick(0, (), 1))
        self.assertEqual(step_attack_input(10, self.pick, queued_presses=1, held=False), AttackTick(0, (), 0))
        self.assertEqual(step_attack_input(1, self.pick, queued_presses=1, held=True), AttackTick(0, (7,), 1))

    def test_held_attack_does_not_repeat_and_item_use_drains_presses(self):
        self.assertEqual(step_attack_input(4, self.pick, queued_presses=0, held=True), AttackTick(3, (), 0))
        self.assertEqual(step_attack_input(0, self.pick, queued_presses=3, held=True, using_item=True),
                         AttackTick(0, (), 0))
        self.assertEqual(step_attack_input(0, MouseOver(PickKind.BLOCK), queued_presses=1, held=True),
                         AttackTick(0, (), 1))

    def test_server_strict_distance_limits_include_height(self):
        for visible, limit in ((True, 6), (False, 3)):
            with self.subTest(visible=visible):
                self.assertTrue(admits_player_attack(7, self.attacker, ServerPlayer(7, (0, 4, limit - 1e-6)),
                                                     visible=visible))
                self.assertFalse(admits_player_attack(7, self.attacker, ServerPlayer(7, (0, 4, limit)), visible=visible))
                self.assertFalse(admits_player_attack(7, self.attacker, ServerPlayer(7, (0, 4.5, limit - 0.01)),
                                                      visible=visible))

    def test_server_resolution_and_protection(self):
        target = ServerPlayer(7, (0, 4, 2))
        self.assertFalse(admits_player_attack(7, self.attacker, None, visible=True))
        self.assertFalse(admits_player_attack(8, self.attacker, target, visible=True))
        self.assertFalse(admits_player_attack(1, self.attacker, self.attacker, visible=True))
        for flag in ({"pvp_allowed": False}, {"target_protected": True}, {"attacker_spectating": True}):
            self.assertFalse(admits_player_attack(7, self.attacker, target, visible=True, **flag))

    def test_client_pick_and_server_admission_use_distinct_positions(self):
        client_view = ClientView((0, 4, 0), head_yaw=0, pitch=0)
        picked = pick_player(client_view, ClientTarget(7, player_bounds((0, 4, 3))))
        attempt = step_attack_input(0, picked, queued_presses=1, held=False).attempts[0]
        self.assertFalse(admits_player_attack(attempt, self.attacker, ServerPlayer(7, (0, 4, 6.1)), visible=True))
        # The server handling a queued ID uses its current distance and visibility.
        self.assertTrue(admits_player_attack(attempt, self.attacker, ServerPlayer(7, (3, 4, -1)), visible=True))

    def test_multiple_attempts_resolve_in_order_against_updated_damage_state(self):
        tick = step_attack_input(0, self.pick, queued_presses=3, held=True)
        self.assertEqual(tick, AttackTick(0, (7, 7, 7), 3))
        damage = PlayerDamageState()
        for attempt, weapon, expected in zip(
            tick.attempts, (Weapon.EMPTY_HAND, Weapon.EMPTY_HAND, Weapon.STONE_SWORD),
            (HitKind.FRESH, HitKind.REJECTED, HitKind.ADDITIONAL),
        ):
            admitted = admits_player_attack(attempt, self.attacker, ServerPlayer(7, (0, 4, 2)), visible=True)
            result = resolve_melee_attempt(MeleeAttacker(weapon), damage, valid_target=admitted)
            self.assertIs(result.kind, expected)
            damage = result.target
        self.assertEqual(damage.health, 14)
        self.assertEqual(damage.hurt_resistant_time, 20)


if __name__ == "__main__":
    unittest.main()
