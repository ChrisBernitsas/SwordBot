"""Resident resets, causal fragments, mixed click caps and packed PPO parity."""

from copy import deepcopy
from dataclasses import replace
from random import Random
import tempfile
import unittest

try:
    import numpy
    import torch
except ImportError:
    torch = None

from physics.native_event_wave import build


@unittest.skipIf(torch is None, "PyTorch and NumPy required")
class NativePoolTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.library = build(cls.folder.name + "/pool.so")
        cls.addClassCleanup(torch.set_num_threads, torch.get_num_threads())
        torch.set_num_threads(1)

    def jobs(self, widths):
        from learning.sustained_v2 import foundation, scenario_job
        def job(i, episode):
            seed = 117400 + i * 41 + episode * widths * 41
            return replace(foundation(scenario_job(seed, (i + episode) % 2, "self", rng=Random(seed))),
                           tick_limit=24 + seed % 9)
        return job

    def test_reset_and_parked_fragment_match_complete_python_games(self):
        from learning.combat_space import CombatSpec
        from learning.native_pool import ArenaAssignment, FragmentCollector
        from learning.nextgen_rollout import Game, play_cohort
        from learning.sustained_v2 import new_actor

        torch.manual_seed(991)
        # Bidirectional variable delays from the ordinary crossed scenario bank.
        job_fn = self.jobs(4)

        def game(i, episode):
            job = replace(job_fn(i, episode), rtt=((7, 96), (56, 143)))
            caps = ((6, 12, 30)[(i + episode) % 3], (4, 10, 20)[(i + 2*episode) % 3])
            return Game(job, actor, {}, other=actor, training=True, measure=False), caps

        actor = new_actor(CombatSpec(3, 30, history=10))

        def assignment(i, episode):
            g, caps = game(i, episode)
            return ArenaAssignment(g, caps)

        fragments = []
        with FragmentCollector(self.library, actor, 4, assignment) as pool:
            for length in (7, 11, 17, 43, 9):
                fragments.append(pool.collect(length))
        for i in range(4):
            expected = []
            for episode in range(100):
                from learning.combat_space import CombatInput
                g, caps = game(i, episode)
                for player, client in g.players.items():
                    client.modern = CombatInput(replace(actor.spec, clicks_per_second=caps[player]))
                expected.append(play_cohort([g])[0])
                if sum(len(b.trajectory) for b in expected) >= sum(f.choices.shape[1] for f in fragments):
                    break
            observed_actions = torch.cat([f.choices[i] for f in fragments])
            observed_values = torch.cat([f.features[i] for f in fragments])
            observed_rewards = torch.cat([f.rewards[i] for f in fragments])
            observed_lp = torch.cat([f.log_probs[i] for f in fragments])
            want = [d for b in expected for d in b.trajectory][:len(observed_actions)]
            torch.testing.assert_close(observed_actions, torch.tensor([d.choices for d in want]))
            torch.testing.assert_close(observed_values, torch.tensor([d.features for d in want]), rtol=1e-6, atol=2e-6)
            torch.testing.assert_close(observed_rewards, torch.tensor([d.reward for d in want]))
            torch.testing.assert_close(observed_lp, torch.tensor([d.log_prob for d in want]), rtol=0, atol=5e-6)
            for offset, f in enumerate(fragments[:-1]):
                if f.bootstrap[i]:
                    torch.testing.assert_close(f.next_features[i], fragments[offset+1].features[i, 0], rtol=0, atol=0)
                    torch.testing.assert_close(f.next_critic[i], fragments[offset+1].critic_inputs[i, 0], rtol=0, atol=0)
        self.assertGreater(sum(len(f.completed) for f in fragments), 4)
        self.assertGreater(sum(f.ticks for f in fragments), 0)

    def test_archive_rotation_and_cache(self):
        from pathlib import Path
        from learning.combat_space import CombatSpec
        from learning.native_pool_league import ActiveArchive, cap_range
        from learning.sustained_v2 import new_actor

        spec = CombatSpec(3, 30)
        path = Path(self.folder.name) / "archive.pt"
        torch.save(new_actor(spec).state_dict(), path)
        archive = ActiveArchive({str(j): path for j in range(6)}, spec, 73, size=2, capacity=3)
        rounds = [archive.rotate() for _ in range(3)]
        self.assertEqual(len({label for group in rounds for label in group}), 6)
        label = rounds[0][0]
        old = archive.model(label)
        self.assertIs(old, archive.model(label))
        self.assertEqual(archive.loads, 1)
        self.assertFalse(next(old.parameters()).requires_grad)
        for label in (*rounds[1], *rounds[2]):
            archive.model(label)
        self.assertEqual(len(archive.cache), 3)
        self.assertEqual((cap_range("fixed", 1.), cap_range("random", 0.),
                          cap_range("curriculum", 0.), cap_range("curriculum", .60)),
                         ((30, 30), (4, 30), (4, 10), (4, 30)))

    def test_fragment_gae_and_complete_optimizer_parity(self):
        from learning.bedwars_train import FEATURES
        from learning.combat_space import CombatSpec
        from learning.league_sequence_ppo import fragment_credit, update, update_fragment
        from learning.native_pool import Fragment
        from learning.nextgen_rollout import Critic, Game, play_cohort
        from learning.sustained_v2 import new_actor

        # Trace stops at a real endpoint, and a live boundary bootstraps.
        got = fragment_credit(torch.tensor([[0., -1., 0.]]), torch.tensor([[False, True, False]]),
                              torch.tensor([[.5, .3, .4]]), torch.tensor([.6]), .95)
        torch.testing.assert_close(got, torch.tensor([.3 - .5 + .95*(-1.3), -1.3, .2]))

        torch.manual_seed(720)
        actor = new_actor(CombatSpec(3, 30, history=2))
        critic = Critic(FEATURES)
        source = play_cohort([Game(self.jobs(2)(i, 0), actor, {}, other=actor, training=True, measure=False)
                              for i in range(2)])
        steps = [d for b in source for d in b.trajectory]
        rows = torch.tensor([[d.features for d in steps]])
        extra = torch.tensor([[x for b in source for x in b.critic_inputs]])
        rewards = torch.tensor([[d.reward for d in steps]])
        f = Fragment(rows, extra, torch.tensor([[d.choices for d in steps]]),
                     torch.tensor([[d.log_prob for d in steps]]), rewards, rewards.ne(0),
                     torch.zeros_like(rows[:, 0]), torch.zeros_like(extra[:, 0]), torch.zeros(1, dtype=torch.bool),
                     0, [])
        self.assertEqual(f.lengths, [len(b.trajectory) for b in source])

        def fit(fragment):
            a, v = deepcopy(actor), deepcopy(critic)
            opt, critic_opt = torch.optim.Adam(a.parameters(), lr=1e-4), torch.optim.Adam(v.parameters(), lr=3e-5)
            if fragment:
                update_fragment(a, opt, v, critic_opt, f, seed=99)
            else:
                update(a, opt, v, critic_opt, source, None, seed=99)
            return a, v, opt, critic_opt

        for left, right in zip(fit(False), fit(True), strict=True):
            torch.testing.assert_close(left.state_dict(), right.state_dict(), rtol=1e-6, atol=2e-6)
