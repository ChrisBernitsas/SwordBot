from collections import defaultdict
from random import Random
import unittest

try:
    import torch
except ImportError:
    torch = None


@unittest.skipIf(torch is None, "optional Torch environment")
class LeagueCriticTests(unittest.TestCase):
    def setUp(self):
        old = torch.get_num_threads()
        torch.set_num_threads(1)
        self.addCleanup(torch.set_num_threads, old)

    def test_balanced_minibatches_never_drop_or_repeat_the_tail(self):
        from learning.pilot import balanced_batches

        order = torch.randperm(6505, generator=torch.Generator().manual_seed(21))
        batches = balanced_batches(order, 8)
        self.assertEqual(len(batches), 8)
        self.assertTrue(torch.equal(torch.cat(batches), order))
        self.assertEqual(sorted({len(b) for b in batches}), [813, 814])

    def test_privileged_capture_alongside_identical_actor_trajectory(self):
        from learning.action_study import FeedForward
        from learning.bedwars_mixed import mixed_job
        from learning.bedwars_rollout import Rollouts, policy_snapshot
        from learning.bedwars_train import FEATURES, SIZES

        policy = FeedForward(SIZES, input_features=FEATURES)
        snapshot = policy_snapshot(policy, (1.,) * len(SIZES))
        pool = Rollouts(1)
        try:
            def jobs(rng):
                return [mixed_job(rng.randrange(100_000), side, "scripted", "Easy") for side in (0, 1)]

            plain, _ = pool.collect(snapshot, Random(44), jobs, None, lambda: None, cohorts=1)
            logged, _ = pool.collect(snapshot, Random(44), jobs, None, lambda: None, cohorts=1, with_critic=True)
        finally:
            pool.close()
        for a, b in zip(plain, logged, strict=True):
            self.assertEqual(a.row, b.row)
            self.assertEqual([(d.features, d.choices, d.log_prob, d.value, d.reward) for d in a.trajectory],
                             [(d.features, d.choices, d.log_prob, d.value, d.reward) for d in b.trajectory])
            self.assertEqual(len(b.trajectory), len(b.critic_inputs))
            own, opponent = b.row["starting_health"]
            self.assertEqual(b.critic_inputs[0][:2], (opponent / 20, (own - opponent) / 20))
            self.assertTrue(all(len(d.features) == FEATURES for d in b.trajectory))

    def test_separate_critic_updates_without_gradient_to_dormant_actor_value_head(self):
        from learning.action_study import FeedForward
        from learning.league_critic import PrivilegedCritic
        from learning.pilot import Decision, WIDTH, optimize

        policy = FeedForward((2, 2), input_features=4)
        critic = PrivilegedCritic(4)
        x = torch.randn(43, 4)
        extra = torch.randn(43, 3)
        with torch.no_grad():
            logits = policy(x, None)[0]
            logp = sum(h.log_softmax(-1)[:, 0] for h in logits.split((2, 2), -1))
            values = critic(x, extra)
        steps = [Decision(tuple(row.tolist()), torch.zeros(WIDTH), (0, 0), float(p), float(v))
                 for row, p, v in zip(x, logp, values)]
        steps[-1].reward = -1
        prior = policy.value.weight.detach().clone()
        value_prior = critic.network[0].weight.detach().clone()
        audit = defaultdict(list)
        optimize(policy, torch.optim.Adam(policy.parameters()), [steps], gamma=1., audit=audit,
                 balance_feedforward=True, privileged=(critic, torch.optim.Adam(critic.parameters()), [extra.tolist()]))
        self.assertTrue(torch.equal(prior, policy.value.weight))
        self.assertFalse(torch.equal(value_prior, critic.network[0].weight))
        self.assertTrue(torch.all(critic(x, extra).abs() <= 1))
        self.assertEqual(audit["batch_decisions"], [43, 43, 43])
