import math
import unittest
from dataclasses import replace

from physics._math import float32
from physics.collision import CollisionBody, resolve_player_push, within_push_range
from physics.geometry import Bounds, player_bounds
from physics.knockback import encode_velocity_packet, melee_knockback
from physics.movement import ClientMovement, FlatGround, MovementInput, step_movement


class CollisionTests(unittest.TestCase):
    def test_scan_expands_horizontally_and_uses_strict_intersection(self):
        updating = Bounds((0, 0, 0), (1, 1, 1))
        margin = float32(0.2)
        touching = Bounds((1 + margin, 0, 0), (2, 1, 1))
        inside = Bounds((math.nextafter(1 + margin, 0), 0, 0), (2, 1, 1))
        above = Bounds((0, 1, 0), (1, 2, 1))
        self.assertFalse(updating.intersects(inside))
        self.assertTrue(within_push_range(updating, inside))
        self.assertFalse(within_push_range(updating, touching))
        self.assertFalse(within_push_range(updating, above))
        self.assertTrue(within_push_range(player_bounds((0, 4, 0)), player_bounds((0.7, 4, 0.7))))

    def test_near_overlap_uses_largest_horizontal_component(self):
        first = CollisionBody((0, 4, 0), (0, 0, 0))
        for x, z in ((0, 0), (0.009, 0.009), (math.nextafter(float32(0.01), 0), 0)):
            other = replace(first, feet=(x, 4, z))
            self.assertEqual(resolve_player_push(first, other, server_side=True), (first.velocity, other.velocity))
        other = replace(first, feet=(float32(0.01), 4, 0))
        self.assertLess(resolve_player_push(first, other, server_side=True)[0][0], 0)

    def test_axis_push_adds_to_existing_motion_and_preserves_vertical(self):
        first = CollisionBody((0, 4, 0), (0.125, -0.0784, 0.25))
        other = CollisionBody((0.25, 4, 0), (0.0625, 0.3, 0))
        impulse = float.fromhex("0x1.99999ap-6")  # mapped Entity.applyEntityCollision
        self.assertEqual(resolve_player_push(first, other, server_side=True), (
            (0.125 - impulse, -0.0784, 0.25), (0.0625 + impulse, 0.3, 0),
        ))

    def test_scan_receiver_supplies_reduction_for_both_players(self):
        first = CollisionBody((0, 4, 0), (0, 0, 0), collision_reduction=0.75)
        other = CollisionBody((0.25, 4, 0.25), (0, 0, 0), collision_reduction=0.5)
        whole = float.fromhex("0x1.99999ap-6")
        a, b = resolve_player_push(first, other, server_side=True)
        self.assertEqual(a, (-whole / 2, 0, -whole / 2))
        self.assertEqual(b, (whole / 2, 0, whole / 2))
        b, a = resolve_player_push(replace(other, velocity=b), replace(first, velocity=a), server_side=True)
        self.assertEqual(a, (-whole * 0.75, 0, -whole * 0.75))
        self.assertEqual(b, (whole * 0.75, 0, whole * 0.75))

    def test_skips_local_scan_spectator_or_nonpushable_neighbor_and_no_clip(self):
        first = CollisionBody((0, 4, 0), (0, 0, 0))
        other = CollisionBody((0.25, 4, 0), (0, 0, 0))
        for a, b, server in (
            (first, other, False),
            (first, replace(other, pushable=False), True),
            (replace(first, no_clip=True), other, True),
            (first, replace(other, no_clip=True), True),
        ):
            self.assertEqual(resolve_player_push(a, b, server_side=server), (a.velocity, b.velocity))

    def test_scans_after_travel_and_collision_motion_feeds_knockback(self):
        ground = FlatGround(height=4)
        mover = ClientMovement((0, 4, 0), (0.2, -0.0784, 0), True)
        target = CollisionBody((0.9, 4, 0), (0, -0.0784, 0))
        before = CollisionBody(mover.position, mover.velocity)
        self.assertEqual(resolve_player_push(before, target, server_side=True), (before.velocity, target.velocity))

        moved = step_movement(mover, MovementInput(), ground, yaw=0)
        a = CollisionBody(moved.position, moved.velocity)
        after_a, after_target = resolve_player_push(a, target, server_side=True)
        self.assertEqual(moved.position, (0.2, 4, 0))
        self.assertFalse(moved.horizontal_collision)
        self.assertLess(after_a[0], moved.velocity[0])
        self.assertEqual(after_target[0], float.fromhex("0x1.56b229e1f1a32p-5"))
        baseline = encode_velocity_packet(melee_knockback(a.feet, target.feet, target.velocity))
        pushed = encode_velocity_packet(melee_knockback(a.feet, target.feet, after_target))
        self.assertGreater(pushed[0], baseline[0])
        self.assertEqual(pushed[1:], baseline[1:])


if __name__ == "__main__":
    unittest.main()
