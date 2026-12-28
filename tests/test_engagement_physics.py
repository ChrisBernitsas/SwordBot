import unittest

from learning.engagement_benchmark import MOTION, gap_projection, jobs
from learning.engagement_opponents import OpeningOpponent, RetreatOpponent
from learning.pilot_env import scenario
from physics.damage import Weapon
from physics.duel import ClientState, Observation, OpponentView, TargetingYaw
from physics.movement import ClientMovement


def observe(gap, *, air=False, vertical=0., hurt=0):
    own = ClientState(ClientMovement((0, 4.4 if air else 4, 0), (0, vertical, 0), not air),
                      20, Weapon.DIAMOND_SWORD, 0, 0, hurt_time=hurt)
    other = OpponentView((0, 4, gap), 180, 0, True, False, Weapon.DIAMOND_SWORD, False, 0)
    return Observation(own, other)


class EngagementTest(unittest.TestCase):
    def test_critical_opener_waits_until_descent_and_only_jumps_once(self):
        opener = OpeningOpponent(5)
        opening = opener.act(observe(2.5))
        self.assertTrue(opening.movement.jump)
        self.assertEqual(opening.attack_presses, 0)
        self.assertEqual(opener.act(observe(2.5, air=True, vertical=.15)).attack_presses, 0)
        hit = opener.act(observe(2.5, air=True, vertical=-.15))
        self.assertEqual(hit.attack_presses, 1)
        self.assertFalse(opener.act(observe(2.5)).movement.jump)
        self.assertEqual(OpeningOpponent(5, jump=False).act(observe(2.5)).attack_presses, 1)

    def test_retreat_turns_away_and_later_reenters(self):
        rival = RetreatOpponent(5)
        self.assertEqual(rival.act(observe(2.5)).attack_presses, 1)
        for _ in range(12):
            action = rival.act(observe(2.5, hurt=10))
            if rival.phase == "retreat":
                break
        self.assertEqual(rival.phase, "retreat")
        self.assertEqual(action.attack_presses, 0)
        self.assertGreaterEqual(abs(action.yaw), 50)
        for _ in range(32):
            action = rival.act(observe(7))
            if rival.phase == "reentry":
                break
        self.assertEqual(rival.phase, "reentry")
        self.assertTrue(action.movement.forward)

    def test_starting_motion_and_clock_profiles_follow_mirrored_roles(self):
        opts = dict(half_separation=(4, 4), yaw_offset=60, approach_motion=MOTION["offset_exit"])
        first, seeds, rtt = scenario(10, False, 75, TargetingYaw.BODY, **opts)
        mirrored, other_seeds, mirrored_rtt = scenario(10, True, 75, TargetingYaw.BODY, **opts)
        self.assertEqual(seeds, other_seeds)
        self.assertEqual(rtt, mirrored_rtt)
        for state, flipped in zip(first.duel.server, reversed(mirrored.duel.server)):
            self.assertEqual(state, flipped)
        a, b = (s.feet for s in first.duel.server)
        current = tuple(tuple(x + v for x, v in zip(s.feet, s.velocity)) for s in first.duel.server)
        _, own, rival = gap_projection((a, b), current)
        self.assertAlmostEqual(own, 0.)
        self.assertAlmostEqual(rival, -.16)

    def test_holdout_is_independent_and_each_cell_is_mirrored(self):
        development = {job[0] for job in jobs("dev")}
        heldout = list(jobs("heldout"))
        self.assertFalse(development & {job[0] for job in heldout})
        pairs = {}
        for seed, slot, *scenario_settings in heldout:
            key = seed, tuple(scenario_settings)
            pairs.setdefault(key, set()).add(slot)
        self.assertTrue(all(slots == {0, 1} for slots in pairs.values()))
