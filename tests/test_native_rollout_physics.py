"""End-to-end native PPO rollouts against the seeded Python collector."""

from collections import defaultdict
from dataclasses import replace
import tempfile
import unittest

try:
    import torch
except ImportError:
    torch = None

from physics.native_event_wave import build


@unittest.skipIf(torch is None, "PyTorch is required for the V2 rollout collector")
class NativeRolloutTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.library = build(cls.folder.name + "/wave.so")
        cls.threads = torch.get_num_threads()
        torch.set_num_threads(1)
        cls.addClassCleanup(torch.set_num_threads, cls.threads)

    def groups(self):
        from random import Random
        from learning.bedwars_train import FEATURES, SIZES
        from learning.combat_space import CombatSpec
        from learning.league_architecture import LeagueActor
        from learning.nextgen_rollout import Actor, Game
        from learning.sustained_v2 import foundation, new_actor, scenario_job

        torch.manual_seed(8271)
        spec = CombatSpec(3, 30, history=10)
        actor = new_actor(spec)
        historical = LeagueActor(SIZES, temperatures=(1.,)*len(SIZES), input_features=FEATURES, recurrent=True, conditional=True).eval()
        with torch.no_grad():
            historical.memory_out.weight.normal_(std=.02)

        jobs = []
        for i in range(32):
            rival = ("Passive", "Self", "Archive", "Retaliation", "Max", "P4", "BlockTrade", "Spacing")[i % 8]
            job = scenario_job(81721+i*17, (i//2)%2, rival, rng=Random(131+i))
            if i % 4 == 0:
                job = foundation(job)
            jobs.append(replace(job, tick_limit=30 + (i % 3)*10))

        def games():
            return [Game(j, actor, {"Archive": historical}, other=actor if j.rival == "Self" else None,
                         sampled=True, training=True, measure=False) for j in jobs]
        return actor, games

    def test_complete_seeded_rollouts_and_ppo(self):
        from learning.bedwars_train import FEATURES
        from learning.league_sequence_ppo import update
        from learning.native_rollout import play_native
        from learning.nextgen_rollout import Critic, play_cohort
        actor, games = self.groups()
        expected = play_cohort(games())
        profile = defaultdict(float)
        self.assertGreater(len({b.row["timeouts"] for b in expected}), 1)
        self.assertEqual({d.choices[6] for b in expected for d in b.trajectory}, {0, 1, 2, 3})
        actual = play_native(self.library, games(), profile=profile)
        self.assertGreater(profile["historical_inference_s"], 0)
        self.assertGreater(profile["v2_inference_s"], 0)
        for a, b in zip(expected, actual, strict=True):
            with self.subTest(seed=a.row["seed"], rival=a.row["rival"]):
                self.assertEqual(a.row, b.row)
                self.assertEqual(len(a.trajectory), len(b.trajectory))
                torch.testing.assert_close(torch.tensor([d.features for d in a.trajectory]), b.features, atol=2e-6, rtol=1e-6)
                torch.testing.assert_close(torch.tensor(a.critic_inputs), b.critic_inputs)
                self.assertEqual([d.choices for d in a.trajectory], [d.choices for d in b.trajectory])
                self.assertEqual([d.reward for d in a.trajectory], [d.reward for d in b.trajectory])
                torch.testing.assert_close(torch.tensor([d.log_prob for d in a.trajectory]),
                                           torch.tensor([d.log_prob for d in b.trajectory]), atol=5e-6, rtol=0)

        from copy import deepcopy
        critic = Critic(FEATURES)
        other_actor, other_critic = deepcopy(actor), deepcopy(critic)
        def learn(a, c, bouts):
            return update(a, torch.optim.Adam(a.parameters(), lr=1e-4),
                          c, torch.optim.Adam(c.parameters(), lr=3e-5), bouts, None, seed=5)
        learn(actor, critic, expected)
        learn(other_actor, other_critic, actual)
        for a, b in ((actor, other_actor), (critic, other_critic)):
            for p, q in zip(a.parameters(), b.parameters(), strict=True):
                torch.testing.assert_close(p, q, atol=2e-6, rtol=1e-6)

    def test_native_width_does_not_change_seeded_rollout(self):
        from learning.sustained_v2 import collect_native
        actor, games = self.groups()
        subset = [g for g in games() if g.job.rival in ("Self", "Retaliation", "Max")]
        jobs = [g.job for g in subset]
        serial, wide = (collect_native(self.library, actor, jobs, frozen={}, opponents={"Self": None},
                                       width=width, sampled=False) for width in (1, len(jobs)))
        for a, b in zip(serial, wide, strict=True):
            self.assertEqual(a.row, b.row)
            self.assertEqual([d.choices for d in a.trajectory], [d.choices for d in b.trajectory])
            torch.testing.assert_close(a.features, b.features, atol=0, rtol=0)
            torch.testing.assert_close(a.critic_inputs, b.critic_inputs, atol=0, rtol=0)
