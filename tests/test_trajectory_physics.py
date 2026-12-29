import unittest

from learning.trajectory import Boundary, FragmentEnd, fragment_advantages


class FragmentCreditTest(unittest.TestCase):
    def test_truncation_and_collection_cut_bootstrap_without_loss(self):
        for kind in (Boundary.TRUNCATED, Boundary.COLLECTION_CUT):
            end = FragmentEnd(kind, .625)
            self.assertEqual(fragment_advantages([0., 0.], [.125, .375], end, gamma=1., gae_lambda=1.), [.5, .25])
            self.assertEqual(fragment_advantages([0., 0.], [.125, .375], end, gamma=.5, gae_lambda=.5),
                             [.046875, -.0625])

    def test_true_terminal_does_not_bootstrap(self):
        self.assertEqual(fragment_advantages([0., -1.], [.125, .375], FragmentEnd(Boundary.TERMINATED),
                                             gamma=1., gae_lambda=1.), [-1.125, -1.375])
        with self.assertRaises(ValueError):
            FragmentEnd(Boundary.TERMINATED, 1.)

    def test_mixed_credit_does_not_chain_adjacent_arenas(self):
        try:
            import torch
        except ImportError:
            self.skipTest("PPO check requires PyTorch")
        from learning.league_sequence_ppo import credit_vectors
        from learning.pilot import Decision
        bouts = [[Decision((), None, (), 0., .25, 0.)], [Decision((), None, (), 0., .5, -1.)]]
        boundaries = [FragmentEnd(Boundary.COLLECTION_CUT, .75), FragmentEnd(Boundary.TERMINATED)]
        adv, target = credit_vectors(bouts, torch.tensor([.25, .5]), 1., boundaries=boundaries)
        self.assertEqual(adv.tolist(), [.5, -1.5])
        self.assertEqual(target.tolist(), [.75, -1.])

    def test_ppo_accepts_nonterminal_fragment_without_outcome_label(self):
        try:
            import torch
        except ImportError:
            self.skipTest("PPO check requires PyTorch")
        from learning.bedwars_train import FEATURES
        from learning.league_sequence_ppo import selected_log_probs, update
        from learning.nextgen_rollout import Actor, Bout, Critic
        from learning.pilot import Decision
        from learning.combat_space import CombatSpec

        spec = CombatSpec(history=0)
        with torch.random.fork_rng(devices=[]):
            torch.manual_seed(189)
            actor, critic = Actor("D", None, spec=spec, allow_multi_tap=True), Critic(FEATURES)
        width, mask = FEATURES + spec.features, spec.max_attack_presses + 1
        rows = torch.cat((torch.zeros(2, width), torch.ones(2, mask)), dim=1)
        heads = actor.given(rows, None)
        choices = torch.stack([head.argmax(-1) for head in heads], dim=-1)
        logps = selected_log_probs(heads, choices).sum(dim=-1).tolist()
        decisions = [Decision(None, None, tuple(pick), lp, 0.) for pick, lp in zip(choices.tolist(), logps)]
        bout = Bout({"seed": 1}, decisions, torch.zeros(2, 3), rows)
        result = update(actor, torch.optim.Adam(actor.parameters()), critic, torch.optim.Adam(critic.parameters()),
                        [bout], None, seed=1, boundaries=[FragmentEnd(Boundary.TRUNCATED, .75)])
        self.assertIsNone(result["critic_rmse"])
        self.assertEqual(result["decisions"], 2)
        self.assertEqual(result["parity"], 0.)
