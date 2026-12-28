import unittest

from learning.engagement_opponents import RetreatOpponent
from learning.pursuit_probe import pursuit_choice
from learning.rehearsal_probe import DEV, HOLDOUT, evaluation_jobs
from physics.damage import Weapon
from physics.duel import ClientState, Observation, OpponentView
from physics.movement import ClientMovement


def sample(gap):
    own = ClientState(ClientMovement((0, 4, 0), (0, 0, 0), True), 20, Weapon.DIAMOND_SWORD, 0, 0)
    other = OpponentView((0, 4, gap), 180, 0, True, False, Weapon.DIAMOND_SWORD, False, 0)
    return Observation(own, other)


class PursuitTest(unittest.TestCase):
    def test_reference_chases_visible_far_target_without_tapping(self):
        self.assertEqual(pursuit_choice(sample(7))[2:], (1, 0, 0, 1, 0))
        self.assertEqual(pursuit_choice(sample(2.5))[-1], 1)
        self.assertEqual(pursuit_choice(sample(2.5), hold=True)[2:], (0, 0, 0, 0, 0))

    def test_stay_away_control_keeps_same_opening_and_never_reenters(self):
        control = RetreatOpponent(5, walk_ticks=8)
        ablation = RetreatOpponent(5, walk_ticks=8, can_return=False)
        for _ in range(12):
            self.assertEqual(control.act(sample(2.5)), ablation.act(sample(2.5)))
        for _ in range(34):
            control.act(sample(7))
            ablation.act(sample(7))
            if control.phase == "reentry":
                break
        self.assertEqual(control.phase, "reentry")
        self.assertEqual(ablation.phase, "retreat")

    def test_rehearsal_selection_and_confirmation_are_disjoint(self):
        early, final = list(evaluation_jobs(False)), list(evaluation_jobs(True))
        self.assertTrue(all(DEV <= row[0] < HOLDOUT for row in early))
        self.assertTrue(all(row[0] >= HOLDOUT for row in final))
        self.assertNotIn("Counterstep", {row[2] for row in early})
        self.assertIn("Counterstep", {row[2] for row in final})
