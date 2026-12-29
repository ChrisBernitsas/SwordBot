import unittest

from diagnostics.combat_live_v2 import landing_reset, rolling_peak
from diagnostics.experiments import plan
from physics._math import float32


class LiveCombatV2Tests(unittest.TestCase):
    def test_rolling_second_releases_exact_boundary(self):
        self.assertEqual(rolling_peak([0, 7, 14, 999_999_999, 1_000_000_000]), 4)
        self.assertEqual(rolling_peak([0, 1_000_000_000, 2_000_000_000]), 1)
        self.assertEqual(rolling_peak([]), 0)

    def test_experiment_matrix_keeps_unbudgeted_and_no_jump_controls(self):
        cases = tuple(plan(("click-budget", "jump-timing"), 2, 23))
        self.assertEqual([c.action for c in cases[:6]], ["quiet", "cadence", "cadence-unlimited"] * 2)
        self.assertEqual(sorted(c.ms for c in cases[6:]), [-1, -1, 0, 0, 35, 35, 70, 70, 105, 105, 150, 150])

    def test_wire_seeded_grounded_jump_changes_y_not_horizontal_displacement(self):
        start = {"jump_state": {"position": (0., 4., 0.), "motion": (.4, .2, 0.), "ground": True}}
        end = {"keys": dict(w=False, s=False, a=False, d=False, jump=True),
               "me": {"yaw": 0., "sprinting": False, "blocking": False,
                      "pos": (.4, 4. + float32(.42), 0.)},
               "motion": (.4 * float32(float32(.6) * float32(.91)),
                          (float32(.42) - .08) * float32(.98), 0.)}
        predicted, pos, velocity = landing_reset(start, end, 0)
        self.assertEqual(predicted.jump_ticks, 10)
        self.assertEqual(pos, 0.)
        self.assertEqual(velocity, 0.)
        end["keys"]["jump"] = False
        after, _, _ = landing_reset(start, end, 0)
        self.assertEqual(after.position, (.4, 4.2, 0.))
