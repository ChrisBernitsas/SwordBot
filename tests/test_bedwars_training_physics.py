import unittest
from collections import Counter
from random import Random

from learning.bedwars_space import OBSERVATION_SIZE
from learning.bedwars_train import (
    FEATURES, LOADOUT, PROMOTION_PAIRS, History, evaluation_jobs, paired_interval, training_jobs,
)
from learning.curriculum_env import Features
from learning.pilot_env import scenario
from physics.duel import TargetingYaw


class BedwarsTrainingTests(unittest.TestCase):
    def test_role_loadouts_and_links_are_independent_and_mirror(self):
        def setup(seed, flipped):
            return scenario(seed, flipped, 75, TargetingYaw.BODY,
                            loadouts=(LOADOUT, LOADOUT), role_rtt_caps=(20, 150))

        snapshots = [setup(seed, False)[0].duel.clients for seed in range(10)]
        self.assertGreater(len({state.weapon for pair in snapshots for state in pair}), 1)
        self.assertTrue(any(a.weapon != b.weapon and a.armor != b.armor and a.health != b.health for a, b in snapshots))
        normal, _, rtt = setup(23, False)
        mirror, _, mirrored_rtt = setup(23, True)
        self.assertEqual(tuple(reversed(normal.duel.clients)), mirror.duel.clients)
        self.assertEqual(mirrored_rtt, rtt)
        self.assertLessEqual(rtt[0], 20)
        self.assertLessEqual(rtt[1], 150)

    def test_training_and_evaluation_seeds_are_disjoint(self):
        train = {job[0] for job in training_jobs(Random(92), 500)}
        dev = {job[0] for job in evaluation_jobs(False)}
        final = {job[0] for job in evaluation_jobs(True)}
        comparison = {job[0] for job in evaluation_jobs(False, compare=True)}
        audit = {job[0] for job in evaluation_jobs(True, audit=True)}
        splits = (train, dev, final, comparison, audit)
        self.assertEqual(len(set.union(*splits)), sum(map(len, splits)))

    def test_promotion_cells_have_mirrored_pairs_and_reject_thin_evidence(self):
        jobs = list(evaluation_jobs(True))
        cells = Counter((style, band) for _, _, style, band, *_ in jobs)
        self.assertTrue(all(count >= 96 for count in cells.values()))
        self.assertIn(("HeldoutRetreat", "approach"), cells)
        old = [dict(seed=seed, side=side, style=style, band=band, mode="sampled", win=0)
               for seed, side, style, band, *_ in jobs if style == "Fixed"]
        new = [dict(row, win=row["side"]) for row in old]
        interval = paired_interval(new, old, lambda r: r["win"])
        self.assertEqual(interval, dict(estimate=.5, low=.5, high=.5, duels=2 * PROMOTION_PAIRS,
                                        seeds=PROMOTION_PAIRS))
        with self.assertRaises(ValueError):
            paired_interval(new[:12], old[:12], lambda r: r["win"])

    def test_historical_opponents_are_opt_in_and_a_minority(self):
        current = list(training_jobs(Random(92), 2000))
        historical = list(training_jobs(Random(92), 2000, profile="gentle", historical=True))
        self.assertFalse(any(job[2].startswith("Frozen") for job in current))
        counts = Counter(job[2] for job in historical)
        self.assertTrue(counts["FrozenV3"] and counts["FrozenV4"])
        self.assertTrue(240 <= counts["FrozenV3"] + counts["FrozenV4"] <= 360)

    def test_legacy_recent_action_history_and_transplant(self):
        try:
            import torch
        except ImportError:
            self.skipTest("optional Torch environment")
        from learning.action_study import FeedForward
        from learning.bedwars_train import transplant
        from learning.curriculum_env import HEADS, IDLE

        reference = FeedForward(HEADS, temperatures=(1.,) * len(HEADS))
        old, expanded = transplant(dict(policy=reference.state_dict(), temperatures=(1.,) * len(HEADS)))
        obs = scenario(42, False, 75, TargetingYaw.BODY)[0].observe(0)
        controls = (IDLE, (5, 3, 1, 2, 0, 1, 1), (1, 4, 0, 1, 1, 0, 0))
        old_features, new_features = Features(), History()
        older = (0.,) * 7
        for action in controls:
            original = old_features.encode(obs)
            values = new_features.encode(obs)
            legacy = (*original, *older, 0.)
            self.assertEqual(len(values), FEATURES)
            self.assertEqual((*values[:30], *values[OBSERVATION_SIZE:]), legacy)
            a, v, _ = old(torch.tensor(legacy), None)
            b, w, _ = expanded(torch.tensor(values), None)
            torch.testing.assert_close(a, b[:sum(HEADS)])
            torch.testing.assert_close(v, w)
            self.assertEqual([head.argmax().item() for head in b[sum(HEADS):].split((2, 4))], [0, 0])
            older = original[-7:]
            old_features.last_action = action
            new_features.record((*action, 0, 0))
