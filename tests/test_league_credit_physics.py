from collections import Counter
from types import SimpleNamespace
import unittest

try:
    import torch
except ImportError:
    torch = None


@unittest.skipIf(torch is None, "optional Torch environment")
class LeagueCreditTests(unittest.TestCase):
    def test_changes_only_actor_credit_and_respects_terminal_boundaries(self):
        from learning.league_sequence_ppo import credit_vectors

        # The first duel wins, the second times out. Values after each endpoint reset.
        trajectories = [[SimpleNamespace(value=v, reward=r) for v, r in ((.25, 0.), (.5, 1.))],
                        [SimpleNamespace(value=v, reward=r) for v, r in ((.1, 0.), (.2, -1.))]]
        previous = torch.tensor([.25, .5, .1, .2])
        a, targets = credit_vectors(trajectories, previous, .95)
        b, targets_b = credit_vectors(trajectories, previous, .99)
        c, targets_c = credit_vectors(trajectories, previous, 1.)
        torch.testing.assert_close(a, torch.tensor([.725, .5, -1.04, -1.2]))
        torch.testing.assert_close(b, torch.tensor([.745, .5, -1.088, -1.2]))
        torch.testing.assert_close(c, torch.tensor([.75, .5, -1.1, -1.2]))
        self.assertTrue(torch.equal(targets, targets_b))
        self.assertTrue(torch.equal(targets, targets_c))
        torch.testing.assert_close(targets, torch.tensor([.975, 1., -.94, -1.]))

    def test_long_horizon_terminal_credit(self):
        from learning.league_sequence_ppo import credit_vectors, variance_by_horizon

        episode = [SimpleNamespace(value=0., reward=float(i == 100)) for i in range(101)]
        for trace in (.95, .99, 1.):
            adv, critic = credit_vectors([episode], torch.zeros(101), trace)
            self.assertAlmostEqual(adv[0].item(), trace ** 100, places=6)
            self.assertAlmostEqual(critic[0].item(), .95 ** 100, places=6)
            self.assertEqual(sum(x["decisions"] for x in variance_by_horizon(adv, [101]).values()), 101)

    def test_credit_evaluation_bank_is_fresh_and_balanced(self):
        from learning.bedwars_mixed import FINAL_SEED_BASE, RTT_RANGES
        from learning.league_architecture_pilot import credit_jobs, replication_jobs

        script, monitor, direct = credit_jobs()
        self.assertEqual((len(script), len(monitor), len(direct)), (576, 144, 144))
        self.assertTrue(set(monitor) < set(script))
        prior = {j.seed for panel in replication_jobs() for j in panel}
        self.assertTrue(prior.isdisjoint(j.seed for j in (*script, *direct)))
        self.assertEqual(Counter(j.rtt for j in direct), {rtt: 36 for rtt in RTT_RANGES})
        for left, right in zip(direct[::2], direct[1::2], strict=True):
            self.assertEqual((left.side, right.side), (0, 1))
            self.assertEqual(left.seed, right.seed)
            self.assertLess(left.seed, FINAL_SEED_BASE)

    def test_credit_recovery_keeps_only_complete_frozen_controls(self):
        from dataclasses import replace
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from learning.league_architecture_pilot import CREDIT_ESTIMATORS, START, credit_jobs, reuse_credit_controls

        script, _, direct = credit_jobs()
        script, direct = script[:2], direct[:2]
        with TemporaryDirectory() as tmp:
            source = Path(tmp)
            manifest = dict(event="start", sha256="frozen", actor_estimators=CREDIT_ESTIMATORS)
            probes = [dict(event="frozen_credit", seed=i) for i in range(4)]
            (source / "progress.jsonl").write_text("".join(json.dumps(r) + "\n" for r in [manifest, *probes]))
            rows = [dict(policy=START, update=0, seed=job.seed, side=job.side, style=job.rival,
                         mode=mode, rival=rival, reversed=reverse)
                    for mode in ("greedy", "sampled")
                    for rival, orientations, jobs in ((None, (False,), script), ("other", (False, True), direct))
                    for reverse in orientations for job in jobs]
            unused = dict(rows[0], policy="untrained-non-reference")
            path = source / "evaluation.jsonl"
            path.write_text("".join(json.dumps(r) + "\n" for r in [*rows, unused]))
            reconstructed = reuse_credit_controls(source, script, direct, ("other",), "frozen")
            self.assertEqual(reconstructed, (probes, tuple(rows)))
            with self.assertRaisesRegex(ValueError, "do not match"):
                reuse_credit_controls(source, script, direct, ("other",), "other-digest")
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                reuse_credit_controls(source, script, (*direct, replace(direct[0], seed=7)), ("other",), "frozen")
