import math
import unittest

from physics.knockback import encode_velocity_packet, melee_knockback
from physics.movement import ClientMovement, FlatGround, MovementInput, apply_velocity_packet, step_movement


class MovementTest(unittest.TestCase):
    floor = FlatGround(height=4.0)
    standing = ClientMovement((0.0, 4.0, 0.0), (0.0, -0.0784, 0.0), on_ground=True)

    def assert_vector(self, actual, expected):
        for component, value in zip(actual, expected):
            self.assertAlmostEqual(component, value, places=13)

    def test_cardinal_keys_and_yaw(self):
        distance = 0.09799998998641968
        cases = (
            (MovementInput(forward=True), 0, (0, 4, distance)),
            (MovementInput(back=True), 0, (0, 4, -distance)),
            (MovementInput(left=True), 0, (distance, 4, 0)),
            (MovementInput(right=True), 0, (-distance, 4, 0)),
            (MovementInput(forward=True), 90, (-distance, 4, 0)),
            (MovementInput(forward=True, back=True, left=True, right=True), 0, (0, 4, 0)),
        )
        for controls, yaw, expected in cases:
            with self.subTest(controls=controls, yaw=yaw):
                state = step_movement(self.standing, controls, self.floor, yaw=yaw)
                self.assert_vector(state.position, expected)
                self.assertTrue(state.on_ground)

    def test_diagonal_does_not_double_speed(self):
        diagonal = step_movement(self.standing, MovementInput(forward=True, left=True),
                                 self.floor, yaw=0)
        self.assertAlmostEqual(diagonal.position[0], diagonal.position[2])
        self.assertAlmostEqual(math.hypot(diagonal.position[0], diagonal.position[2]), 0.1, places=6)

    def test_sprint_jump_and_air_factor_match_mapped_java(self):
        jump = step_movement(self.standing, MovementInput(forward=True, left=True, sprint=True, jump=True),
                             self.floor, yaw=-37.25)
        self.assert_vector(jump.position, (0.2498633787035942, 4.419999986886978, 0.17671779543161392))
        self.assert_vector(jump.velocity, (0.13642542061833351, 0.33319999363422365, 0.09648792751298751))
        self.assertTrue(jump.sprinting)
        self.assertFalse(jump.on_ground)
        back = step_movement(jump, MovementInput(back=True), self.floor, yaw=-37.25)
        self.assertFalse(back.sprinting)
        self.assert_vector(back.position, (0.3708662120389721, 4.7531999805212015, 0.2529248420910677))
        self.assert_vector(back.velocity, (0.11011258150861945, 0.24813599859094576, 0.06934841445871226))
        coast = step_movement(back, MovementInput(back=True), self.floor, yaw=-37.25)
        self.assert_vector(coast.velocity, (0.08940663973876255, 0.16477328182606651, 0.048910441122041466))

    def test_airborne_input_and_gravity(self):
        initial = ClientMovement((0, 5, 0), (0, 0, 0), on_ground=False)
        state = step_movement(initial, MovementInput(left=True, jump=True), self.floor, yaw=90)
        self.assert_vector(state.position, (0, 5, 0.019600000232458115))
        self.assert_vector(state.velocity, (0, -0.0784000015258789, 0.017836000725567347))
        self.assertEqual(state.jump_ticks, 0)

    def test_exact_contact_and_landing_use_start_of_tick_friction(self):
        initial = ClientMovement((0, 5, 0), (0.2, -1, 0), on_ground=False)
        touch = step_movement(initial, MovementInput(), self.floor, yaw=0)
        self.assertEqual(touch.position[1], 4)
        self.assertFalse(touch.on_ground)
        landing = step_movement(touch, MovementInput(), self.floor, yaw=0)
        self.assertTrue(landing.on_ground)
        self.assertAlmostEqual(landing.velocity[0], 0.2 * 0.91 ** 2)
        self.assertAlmostEqual(landing.velocity[1], -0.0784)
        grounded = step_movement(landing, MovementInput(), self.floor, yaw=0)
        self.assertAlmostEqual(grounded.velocity[0], 0.2 * 0.91 ** 3 * 0.6)

    def test_small_velocity_threshold_and_floor_slipperiness(self):
        initial = ClientMovement((0, 4, 0), (0.00499, -0.0784, 0.005), on_ground=True)
        stone = step_movement(initial, MovementInput(), self.floor, yaw=0)
        slippery = step_movement(initial, MovementInput(), FlatGround(4, 0.98), yaw=0)
        self.assertEqual(stone.position, (0, 4, 0.005))
        self.assertEqual(slippery.position, stone.position)
        self.assertGreater(slippery.velocity[2], stone.velocity[2])

    def test_melee_packet_replaces_motion_and_then_advances(self):
        initial = ClientMovement((0, 4, 0), (0.15, -0.0784, 0), on_ground=True)
        velocity = melee_knockback((0, 4, -2), initial.position, initial.velocity)
        assigned = apply_velocity_packet(initial, encode_velocity_packet(velocity))
        self.assertEqual(assigned.position, initial.position)
        self.assertTrue(assigned.on_ground)
        self.assertEqual(assigned.velocity, (0.075, 0.36075, 0.4))
        next_tick = step_movement(assigned, MovementInput(), self.floor, yaw=0)
        self.assert_vector(next_tick.position, (0.075, 4.36075, 0.4))
        self.assertFalse(next_tick.on_ground)
        self.assertAlmostEqual(next_tick.velocity[2], 0.4 * 0.6 * 0.91)


if __name__ == "__main__":
    unittest.main()
