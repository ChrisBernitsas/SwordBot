from collections import Counter
import unittest

import torch

from learning.action_study import FeedForward
from learning.bedwars_rollout import SIZES, policy_snapshot
from learning.bedwars_train import FEATURES
from learning.combat_migration import legacy_indices
from learning.nextgen_crossed import panel
from learning.nextgen_pilot import EVAL, LEARNED, OPPONENTS, direct_jobs, job_stream, stage_job
from learning.nextgen_rollout import Actor, SPEC


class NextgenTest(unittest.TestCase):
    def test_matching_and_separate_eval(self):
        b, c, d = (job_stream(159, arm) for arm in ("B", "C", "D"))
        beginner = set()
        for _ in range(80):
            bj, _ = next(b)
            cj, _ = next(c)
            dj, rng = next(d)
            self.assertEqual(bj, cj)
            self.assertEqual(dj, bj)
            beginner.add(stage_job(dj, rng, 0.).rival)
        self.assertIn("Passive", beginner)
        self.assertIn("Limited", beginner)
        known = {name for names in OPPONENTS for name in names}
        self.assertTrue({"AirReentry", "PatientBlock", "WideCounter", "HeldoutRetreat"} <= set(EVAL)-known)
        rows = direct_jobs(403_950_000)
        self.assertEqual({r.side for r in rows}, {0, 1})
        self.assertEqual(len({r.seed for r in rows}) * 2, len(rows))
        self.assertIn("B-73907", LEARNED)

    def test_crossed_bank_has_same_count_per_distance_kit_and_latency(self):
        cells = Counter((r.band, r.armor, r.rtt) for r in panel())
        self.assertEqual(len(cells), 48)
        self.assertEqual(set(cells.values()), {4})

    def test_fresh_actor_cannot_read_the_legacy_critic_lane(self):
        width = FEATURES + SPEC.features + 2
        actor = Actor("D", None)
        first = torch.zeros(2, width)
        first[:, -2:] = 1.
        first[1, :FEATURES] = torch.linspace(-2., 2., FEATURES)
        result = actor.given(first, None)
        for head in result:
            torch.testing.assert_close(head[0], head[1], atol=0, rtol=0)

    def test_v2_unlocked_prior_and_budget_mask(self):
        temp = (1.,)*len(SIZES)
        old = FeedForward(SIZES, temperatures=temp, input_features=FEATURES)
        new = Actor("C", policy_snapshot(old, temp))
        row = torch.zeros(2, FEATURES + SPEC.features + 2)
        row[:, -2] = 1.
        row[0, -1] = 1.
        logits = new.given(row, None)
        old_heads = old(row[..., :FEATURES], None)[0].split(SIZES, -1)
        mapping = legacy_indices(SIZES)
        for head in (0, 1):
            p = logits[head][0].softmax(-1)
            self.assertAlmostEqual(p[list(mapping[head])].sum().detach().item(), .985, places=6)
            torch.testing.assert_close(logits[head][0, list(mapping[head])].softmax(-1), old_heads[head][0].softmax(-1))
        self.assertEqual(logits[6][1].softmax(-1).tolist(), [1., 0.])
