from collections import Counter
from random import Random
import unittest

from learning.pursuit_imitation import quantize
from learning.pursuit_learning import train_jobs
from learning.pursuit_task import BASES, direct, jobs, reach


class PursuitLearningTests(unittest.TestCase):
    def test_training_quota_and_open_eval_seeds(self):
        rows = list(train_jobs(Random(5), 0, 100))
        self.assertEqual(sum(len(row) == 8 for row in rows), 27)
        splits = [set(job[0] for job in jobs(name, 8)) for name in BASES]
        self.assertEqual(len(set.union(*splits)), sum(map(len, splits)))
        self.assertFalse(set.union(*splits) & {row[0] for row in rows})
        self.assertEqual(Counter(row[2] for row in rows if len(row) == 8).keys(), {"Max", "Fixed"})

    def test_direct_can_catch_walk_but_not_uninterrupted_sprint(self):
        walk = next(jobs("calibration", 1))
        control = (*walk[:2], "sprint", *walk[3:])
        self.assertIsNotNone(direct(walk)["reach_tick"])
        self.assertIsNone(direct(control)["reach_tick"])

    def test_geometry_and_approximate_turn_labels(self):
        self.assertTrue(reach((0, 4, 0), (0, 4, 3.3)))
        self.assertFalse(reach((0, 4, 0), (0, 4, 3.6)))
        self.assertEqual(quantize(40, (0, 180))[1], 0)
        self.assertEqual(quantize(.15 * 8, (-8, 0, 8)), (2, .25))
