from dataclasses import replace
import unittest

try:
    import torch
except ImportError:
    torch = None


@unittest.skipIf(torch is None, "optional Torch environment")
class LeagueCoordinationTests(unittest.TestCase):
    def test_modal_first_quantile_preserves_all_categorical_marginals(self):
        from learning.league_coordination_probe import quantile

        p = torch.tensor([[.2, .1, .7, 0.]]).repeat(1000, 1)
        draws = (torch.arange(len(p), dtype=torch.float64) + .5) / len(p)
        for modal_first in (False, True):
            picks = torch.tensor(quantile(p, draws, modal_first=modal_first))
            self.assertEqual(picks.bincount(minlength=4).tolist(), [200, 100, 700, 0])
        self.assertEqual(quantile(p[:1], draws[:1], modal_first=True), [2])

    def test_direct_and_probe_banks_mirror_roles_and_seal_promotion(self):
        from learning.bedwars_mixed import FINAL_SEED_BASE
        from learning.league_coordination import direct_bank
        from learning.league_coordination_probe import probe_bank

        direct, probe = tuple(direct_bank()), tuple(probe_bank())
        self.assertEqual((len(direct), len(probe)), (384, 96))
        self.assertTrue({j.seed for j in direct}.isdisjoint({j.seed for j in probe}))
        for jobs in (direct, probe):
            for first, second in zip(jobs[::2], jobs[1::2], strict=True):
                self.assertEqual((first.side, second.side), (0, 1))
                self.assertEqual(replace(first, side=1), second)
                self.assertLess(first.seed, FINAL_SEED_BASE)

    def test_observational_probe_preserves_the_original_sampled_outcome(self):
        from learning.action_study import FeedForward
        from learning.bedwars_rollout import SeededCollector
        from learning.bedwars_train import FEATURES, SIZES
        from learning.league_coordination import direct_bank
        from learning.league_coordination_probe import ProbeCollector

        threads = torch.get_num_threads()
        self.addCleanup(torch.set_num_threads, threads)
        torch.set_num_threads(1)
        with torch.random.fork_rng():
            torch.manual_seed(927)
            model = FeedForward(SIZES, input_features=FEATURES)
        jobs = tuple(direct_bank())[:2]
        base = SeededCollector(model, None, lambda: None, False, sampled=True, current_rival=model)
        original = [m.result() for m in base.collect(jobs)]
        probe = ProbeCollector(model, model, "sampled").collect(jobs)
        self.assertEqual(original, [m.result() for m in probe])
        for match in probe:
            counts = match.coordination
            self.assertEqual(counts["decisions"], match.result()["behavior"]["decisions"])
            self.assertEqual(sum(n for key, n in counts.items() if key.startswith("combo:")), counts["decisions"])
