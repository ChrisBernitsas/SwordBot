from collections import Counter
import unittest

try:
    import torch
except ImportError:
    torch = None


@unittest.skipIf(torch is None, "optional Torch environment")
class LeagueActorRateTests(unittest.TestCase):
    def test_frozen_temperature_multiplier_changes_only_the_selected_logits(self):
        from learning.action_study import FeedForward
        from learning.bedwars_rollout import load_snapshot, policy_snapshot
        from learning.league_actor_lr import COOL, tempered

        temperatures = (1., .55, .7)
        model = FeedForward((3, 2, 4), input_features=5, temperatures=temperatures)
        x = torch.zeros(2, 5)
        orig = model(x, None)[0]
        all_cool = load_snapshot(policy_snapshot(model, tempered(temperatures, COOL)))(x, None)[0]
        half_head = load_snapshot(policy_snapshot(model, tempered(temperatures, COOL, 1)))(x, None)[0]
        torch.testing.assert_close(all_cool, orig / COOL)
        torch.testing.assert_close(half_head[:, 3:5], orig[:, 3:5] / COOL)
        self.assertTrue(torch.equal(half_head[:, :3], orig[:, :3]))
        self.assertTrue(torch.equal(half_head[:, 5:], orig[:, 5:]))
        self.assertTrue(torch.equal(all_cool.argmax(-1), orig.argmax(-1)))

    def test_evaluation_preserves_mirrored_cases_and_probe_subset(self):
        from learning.bedwars_mixed import FINAL_SEED_BASE, RTT_RANGES
        from learning.league_actor_lr import evaluation_bank

        panel, head, direct = evaluation_bank()
        self.assertEqual([len(j) for j in (panel, head, direct)], [576, 144, 72])
        self.assertEqual(Counter(j.rival for j in panel if j.stratum == "anchor"),
                         {"Max": 96, "Fixed": 96, "Counterstep": 96})
        self.assertTrue(set(head) < set(panel))
        self.assertEqual({j.rtt for j in direct}, set(RTT_RANGES[:3]))
        for sample in (panel, head, direct):
            for left, right in zip(sample[::2], sample[1::2], strict=True):
                self.assertEqual((left.side, right.side), (0, 1))
                self.assertEqual(left.seed, right.seed)
                self.assertLess(left.seed, FINAL_SEED_BASE)

    def test_forward_kl_sums_independent_heads(self):
        from learning.league_ppo_comparison import policy_kl

        old = (torch.tensor([[0., 0.]]), torch.tensor([[0., 0.]]))
        new = (torch.tensor([[0., 1.]]), old[1])
        result = policy_kl(old, new)
        joint_old = (old[0][:, :, None] + old[1][:, None, :]).flatten(1)
        joint_new = (new[0][:, :, None] + new[1][:, None, :]).flatten(1)
        expected = torch.nn.functional.kl_div(joint_new.log_softmax(-1), joint_old.softmax(-1), reduction="sum")
        self.assertAlmostEqual(result["joint"], expected.item(), places=6)
        self.assertAlmostEqual(result["heads"][1], 0.)
