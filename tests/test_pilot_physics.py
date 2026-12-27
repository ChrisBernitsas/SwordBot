"""Guard seed mirroring and the single-tap pilot action adapter."""

from itertools import product
import unittest

from learning.pilot_env import FEATURES, HEADS, Features, play, scenario, tactics
from physics.duel import TargetingYaw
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


if __name__ == "__main__":
    unittest.main()
