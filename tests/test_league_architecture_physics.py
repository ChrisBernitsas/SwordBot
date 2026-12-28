from itertools import product
from random import Random
import unittest

try:
    import torch
except ImportError:
    torch = None


@unittest.skipIf(torch is None, "optional Torch environment")
class LeagueArchitectureTests(unittest.TestCase):
    def setUp(self):
        previous = torch.get_num_threads()
        torch.set_num_threads(1)
        self.addCleanup(torch.set_num_threads, previous)

    def test_conditional_joint_distribution_normalizes_and_rollout_matches_teacher_forcing(self):
        from learning.league_architecture import LeagueActor
        from learning.league_sequence_ppo import selected_log_probs

        actor = LeagueActor((2,) * 9, temperatures=(.7,) * 9, input_features=4, conditional=True)
        with torch.no_grad():
            for layer in actor.prefix_adapters:
                if layer is not None:
                    layer.weight.normal_(std=.4)
            state = actor.encode_sequence(torch.ones(1, 4))[0]
            combinations = torch.tensor(list(product(range(2), repeat=9)))
            probs = selected_log_probs(actor.given(state.expand(len(combinations), -1), combinations), combinations)
            self.assertAlmostEqual(probs.sum(-1).exp().sum().item(), 1., places=6)
            states = state.expand(127, -1)
            chosen, recorded = actor.choose(states, torch.rand(127, 9, dtype=torch.float64))
            torch.testing.assert_close(recorded, selected_log_probs(actor.given(states, chosen), chosen))
            for h in actor.given(state, torch.zeros((1, 9), dtype=torch.long)):
                self.assertTrue(torch.isfinite(h).all())

    def test_recurrent_selections_reset_and_match_stepwise_after_nonzero_updates(self):
        from learning.league_architecture import LeagueActor
        from learning.league_sequence_ppo import Sequences

        actor = LeagueActor((2,) * 9, temperatures=None, input_features=5, recurrent=True)
        with torch.no_grad():
            actor.memory_out.weight.normal_(std=.2)
        paths = [torch.randn(n, 5) for n in (47, 19, 75)]
        packed = Sequences(torch.cat(paths), [len(x) for x in paths])
        expected = []
        for path in paths:
            hidden = None
            for observation in path:
                state, hidden = actor.encode_sequence(observation[None, None, :], hidden)
                expected.append(state[0, 0])
        expected = torch.stack(expected)
        torch.testing.assert_close(packed.encoded(actor), expected)
        for k in (0., 100.):
            packed.padded[~packed.valid] = k
            batches = packed.minibatches(torch.Generator().manual_seed(3), 6)
            self.assertEqual(max(map(len, batches)) - min(map(len, batches)), 1)
            self.assertEqual(torch.cat(batches).sort().values.tolist(), list(range(len(expected))))
            for ids in batches:
                torch.testing.assert_close(packed.batch(actor, ids), expected[ids], atol=2e-6, rtol=1e-5)

    def test_full_conditional_gru_optimizer_keeps_actions_and_critic_separate(self):
        from learning.action_study import FeedForward
        from learning.league_architecture import LeagueActor
        from learning.league_critic import PrivilegedCritic
        from learning.league_sequence_ppo import update
        from learning.pilot import Decision, WIDTH
        from learning.bedwars_rollout import Episode

        heads = (2,) * 9
        actor = LeagueActor(heads, temperatures=None, input_features=4, recurrent=True, conditional=True)
        teacher = FeedForward(heads, input_features=4)
        critic = PrivilegedCritic(4)
        bouts = []
        for n, terminal in ((22, -1), (35, 1), (19, -1)):
            x = torch.rand(n, 4)
            with torch.no_grad():
                state = actor.encode_sequence(x[None])[0][0]
                a, lp = actor.choose(state, torch.rand(n, len(heads), dtype=torch.float64))
            decisions = [Decision(tuple(v.tolist()), torch.zeros(WIDTH), tuple(control.tolist()), float(p), 0.)
                         for v, control, p in zip(x, a, lp.sum(-1), strict=True)]
            decisions[-1].reward = terminal
            bouts.append(Episode(dict(reward=terminal, stratum="rehearsal"), [], decisions, [(0., .7, 1.)] * n))
        value = actor.value.weight.detach().clone()
        first = critic.network[0].weight.detach().clone()
        result = update(actor, torch.optim.Adam(actor.parameters()), critic, torch.optim.Adam(critic.parameters()),
                        bouts, teacher, 951)
        self.assertEqual(result["decisions"], 76)
        self.assertLess(result["parity"], 1e-5)
        self.assertTrue(torch.equal(value, actor.value.weight))
        self.assertFalse(torch.equal(first, critic.network[0].weight))
        self.assertGreater(actor.memory_out.weight.abs().sum().item(), 0)
        self.assertGreater(actor.prefix_adapters[6].weight.abs().sum().item(), 0)

    def test_replication_panels_are_fresh_mirrored_and_cover_rtt(self):
        from collections import Counter
        from dataclasses import replace

        from learning.bedwars_mixed import FINAL_SEED_BASE, RTT_RANGES
        from learning.league_architecture_pilot import evaluation_jobs, replication_jobs

        original = {job.seed for group in evaluation_jobs() for job in group}
        script, monitor, direct = replication_jobs()
        self.assertEqual((len(script), len(monitor), len(direct)), (576, 144, 192))
        self.assertTrue(set(monitor) < set(script))
        self.assertTrue(original.isdisjoint(job.seed for job in (*script, *direct)))
        self.assertTrue({j.seed for j in script}.isdisjoint(j.seed for j in direct))
        self.assertEqual(Counter(j.rtt for j in direct), {rtt: 48 for rtt in RTT_RANGES})
        for left, right in zip(direct[::2], direct[1::2], strict=True):
            self.assertEqual((left.side, right.side), (0, 1))
            self.assertEqual(replace(left, side=1), right)
            self.assertLess(right.seed, FINAL_SEED_BASE)

    def test_updated_architecture_replays_across_workers(self):
        from learning.bedwars_mixed import mixed_job
        from learning.bedwars_rollout import Rollouts, CURRENT, policy_snapshot
        from learning.bedwars_train import FEATURES, SIZES
        from learning.league_architecture import LeagueActor

        with torch.random.fork_rng():
            torch.manual_seed(706)
            model = LeagueActor(SIZES, temperatures=(1.,) * 9, input_features=FEATURES,
                                recurrent=True, conditional=True)
            with torch.no_grad():
                model.memory_out.weight.normal_(std=.15)
                model.prefix_adapters[6].weight.normal_(std=.2)
        snapshot = policy_snapshot(model, (1.,) * 9)
        def jobs(rng):
            return [mixed_job(rng.randrange(100000), side, "self-play", CURRENT) for side in (0, 1)]

        rows = []
        for workers in (1, 2):
            pool = Rollouts(workers)
            try:
                bouts, _ = pool.collect(snapshot, Random(159), jobs, None, lambda: None, cohorts=2, with_critic=True)
                rows.append([(b.row, b.critic_inputs, [(s.features, s.choices, s.log_prob) for s in b.trajectory])
                             for b in bouts])
            finally:
                pool.close()
        self.assertEqual(*rows)
