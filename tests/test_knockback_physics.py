import unittest

from physics.knockback import decode_velocity_packet, encode_velocity_packet, melee_knockback


class KnockbackTest(unittest.TestCase):
    def test_normal_hit_with_residual_motion(self):
        velocity = melee_knockback((5, 4, 5), (8, 7, 9), (0.2, -0.2, -0.4))
        # A 3-4-5 direction adds 0.24 X and 0.32 Z after halving prior motion.
        for actual, expected in zip(velocity, (0.34, 0.30, 0.12)):
            self.assertAlmostEqual(actual, expected)
        self.assertEqual(encode_velocity_packet(velocity), (2720, 2400, 960))

    def test_grounded_normal_and_aligned_sprint(self):
        positions = ((0, 4, 0), (-2, 4, 0))
        motion = (0, -0.0784, 0)
        self.assertEqual(encode_velocity_packet(melee_knockback(*positions, motion)), (-3200, 2886, 0))
        sprint = melee_knockback(*positions, motion, attacker_yaw=90, sprinting=True)
        self.assertEqual(encode_velocity_packet(sprint), (-7200, 3686, 0))

    def test_perpendicular_and_opposed_yaw(self):
        perpendicular = melee_knockback((0, 0, 0), (1, 0, 0), (0, 0, 0), sprinting=True)
        opposed = melee_knockback((0, 0, 0), (0, 0, -1), (0, 0, 0), sprinting=True)
        self.assertEqual(encode_velocity_packet(perpendicular), (3200, 4000, 4000))
        # Float 0.4 is just above 0.4, so 0.5 minus it truncates to 799.
        self.assertEqual(encode_velocity_packet(opposed), (0, 4000, 799))

    def test_non_cardinal_yaw_matches_mapped_java(self):
        velocity = melee_knockback((0, 0, 0), (2, 0, 3), (0.04, -0.0784, -0.2),
                                   attacker_yaw=-36.25, sprinting=True)
        self.assertEqual(encode_velocity_packet(velocity), (4300, 3686, 5088))

    def test_vertical_cap_precedes_sprint_and_has_no_lower_bound(self):
        positions = ((0, 0, 0), (0, 0, 1))
        rising = melee_knockback(*positions, (0, 2, 0), sprinting=True)
        falling = melee_knockback(*positions, (0, -2, 0))
        self.assertAlmostEqual(rising[1], 0.5)
        self.assertAlmostEqual(falling[1], -0.6)
        self.assertEqual(encode_velocity_packet(rising), (0, 4000, 7200))
        self.assertEqual(encode_velocity_packet(falling), (0, -4799, 3200))

    def test_near_overlap_requires_resolved_direction(self):
        args = ((0, 0, 0), (0.009, 1, 0), (0, 0, 0))
        with self.assertRaisesRegex(ValueError, "outward"):
            melee_knockback(*args)
        velocity = melee_knockback(*args, overlap_direction=(0, -1))
        self.assertEqual(encode_velocity_packet(velocity), (0, 3200, -3200))
        with self.assertRaisesRegex(ValueError, "nonzero"):
            melee_knockback(*args, overlap_direction=(0, 0))

    def test_wire_clamp_and_signed_truncation(self):
        self.assertEqual(encode_velocity_packet((4.1, -4.3, -0.000249)), (31200, -31200, -1))
        self.assertEqual(encode_velocity_packet((0.000249, -0.000124, 0.0)), (1, 0, 0))
        self.assertEqual(decode_velocity_packet((31200, -31200, -1)), (3.9, -3.9, -0.000125))
