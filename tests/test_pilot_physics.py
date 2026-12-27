"""Guard seed mirroring and the single-tap pilot action adapter."""

from itertools import product
from dataclasses import replace
import unittest

from learning.pilot_env import FEATURES, HEADS, Features, play, scenario, tactics
from physics.duel import Duel, DuelAction, DuelConfig, PlayerSetup, TargetingYaw
from physics.movement import ClientMovement
from physics.scheduler import DuelScheduler
from physics.scripted import ScriptedOpponent


class PilotTests(unittest.TestCase):
    def test_feature_width_and_default_action(self):
        scheduler, _, _ = scenario(19, False, 75, TargetingYaw.BODY)
        observation = scheduler.observe(0)
        reference = ScriptedOpponent("Medium", seed=11).act(observation)
        encoder = Features()
        self.assertEqual(len(encoder.encode(observation, reference)), FEATURES)
        self.assertEqual(tactics(observation, reference, (0, 0, 0)), reference)
        for choices in product(*(range(n) for n in HEADS)):
            action = tactics(observation, reference, choices)
            self.assertIn(action.attack_presses, (0, 1))
            self.assertFalse(action.attack_held or action.block)
            self.assertIsNone(action.weapon)
            self.assertEqual((action.yaw, action.pitch), (reference.yaw, reference.pitch))
            self.assertFalse(action.movement.forward and action.movement.back)

    def test_swapped_slots_preserve_logical_match(self):
        factory = lambda seed: ScriptedOpponent("Medium", seed=seed)
        ordinary = play(285, False, "Hard", factory, max_rtt_ms=150)
        mirrored = play(285, True, "Hard", factory, max_rtt_ms=150)
        self.assertEqual(ordinary, mirrored)
        self.assertNotEqual(*ordinary.rtt_ms)
        self.assertGreater(ordinary.taps, 0)

    def test_policy_tap_travel_and_jump_reach_scheduler(self):
        def trial(choices):
            setups = [PlayerSetup(ClientMovement((0, 4, z), (0, -.0784, 0), True)) for z in (0, 2.3)]
            duel = Duel(*setups, config=DuelConfig(targeting_yaw=TargetingYaw.BODY))
            scheduler = DuelScheduler(duel)
            reference = ScriptedOpponent("Medium").act(scheduler.observe(0))
            reference = replace(reference, yaw=0, pitch=0, attack_presses=0)
            frame = scheduler.step_observed(
                lambda player, _, observation: DuelAction() if player else tactics(observation, reference, choices))
            return frame, duel.clients[0].movement.position

        tap, forward = trial((1, 1, 0))
        skip, back = trial((2, 3, 0))
        _, jumped = trial((2, 2, 2))
        self.assertEqual(len(tap.server.attacks), 1)
        self.assertTrue(tap.server.attacks[0].damage.accepted)
        self.assertFalse(skip.server.attacks)
        self.assertGreater(forward[2], 0)
        self.assertLess(back[2], 0)
        self.assertGreater(jumped[1], 4)


if __name__ == "__main__":
    unittest.main()
