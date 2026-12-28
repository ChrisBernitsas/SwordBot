import unittest
from random import Random

from learning.bedwars_space import OBSERVATION_SIZE
from learning.bedwars_train import FEATURES, LOADOUT, History, evaluation_jobs, training_jobs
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
        self.assertFalse((train & dev) | (train & final) | (dev & final))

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
