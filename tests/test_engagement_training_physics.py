from collections import Counter
from random import Random
import unittest

from learning.engagement_train import DEV, FINAL, TRAIN_BASE, evaluations, retention, scenarios


class EngagementTrainingTests(unittest.TestCase):
    def test_training_mix_and_seed_isolation(self):
        jobs = list(scenarios(Random(381), 5000))
        self.assertTrue(all(job[0] >= TRAIN_BASE for job in jobs))
        self.assertEqual(jobs, list(scenarios(Random(381), 5000)))
        counts = Counter(job[3] for job in jobs)
        for name, weight in (("close", .30), ("approach", .50), ("long", .20)):
            self.assertAlmostEqual(counts[name] / len(jobs), weight, delta=.025)
        self.assertEqual({job[2] for job in jobs}, {"Max", "Fixed", "OpeningCrit", "Grounded", "CatchableRetreat"})
        self.assertTrue(all(job[3] == "close" for job in jobs if job[2] in ("Max", "Fixed")))

    def test_selection_never_uses_heldout_seeds_or_counterstep(self):
        dev, holdout = list(evaluations(False)), list(evaluations(True))
        self.assertTrue(all(DEV <= job[0] < FINAL for job in dev))
        self.assertTrue(all(FINAL <= job[0] < TRAIN_BASE for job in holdout))
        self.assertNotIn("Counterstep", {job[2] for job in dev})
        self.assertIn("Counterstep", {job[2] for job in holdout})
        self.assertIn("HeldoutRetreat", {job[2] for job in holdout})

    def test_retention_checks_every_opponent_and_mode(self):
        key = "Counterstep/retention"
        baseline = {mode: {key: dict(wins_rate=.9, timeouts_rate=0)} for mode in ("greedy", "sampled")}
        candidate = {"greedy": {key: dict(wins_rate=.85, timeouts_rate=.07)},
                     "sampled": {key: dict(wins_rate=.85, timeouts_rate=0)}}
        self.assertEqual(retention(candidate, baseline), {"greedy/" + key: False, "sampled/" + key: True})
