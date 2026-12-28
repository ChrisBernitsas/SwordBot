from collections import Counter
from random import Random
import unittest

try:
    import torch
except ImportError:
    torch = None


@unittest.skipIf(torch is None, "optional Torch environment")
class EvolvingLeagueTests(unittest.TestCase):
    def test_weighted_plan_keeps_shares_and_calibrates_only_scripts(self):
        from learning.bedwars_evolving_league import KIT_CAP, SCRIPTED, jobs_for
        from learning.bedwars_league import BOUTS, COHORTS
        from learning.bedwars_league_equipment import SEVERITIES

        counts = Counter()
        historical = {"ArchiveOne": .8, "ArchiveTwo": .2}
        rng = Random(765)
        randomized = set()
        targeted = set()
        for update in range(30):
            plan = jobs_for(765, update, historical)
            jobs = [job for _ in range(COHORTS) for job in plan(rng)]
            self.assertEqual(Counter(j.side for j in jobs), {0: BOUTS // 2, 1: BOUTS // 2})
            for j in jobs:
                self.assertEqual(j.potential_scale, 0.)
                counts[j.stratum] += 1
                if j.equipment_focus:
                    self.assertEqual(j.stratum, "scripted")
                    self.assertLessEqual(SEVERITIES.index(j.equipment_focus), SEVERITIES.index(KIT_CAP[j.rival]))
                    targeted.add(j.rival)
                if j.stratum == "historical":
                    self.assertIn(j.rival, historical)
                    counts[j.rival] += 1
                if j.stratum == "scripted":
                    self.assertIn(j.rival, SCRIPTED)
                    randomized.add(j.rival)
        self.assertEqual(targeted, set(KIT_CAP))
        self.assertEqual(randomized, set(SCRIPTED))
        self.assertEqual([counts[k] for k in ("scripted", "self-play", "historical", "rehearsal")],
                         [504, 360, 288, 288])
        self.assertGreater(counts["ArchiveOne"], 2 * counts["ArchiveTwo"])

    def test_rating_panels_are_mirrored_disjoint_and_cross_latency(self):
        from learning.bedwars_evolving_league import development, sparring
        from learning.bedwars_mixed import FINAL_SEED_BASE, RTT_RANGES

        before = {j.seed for j in development()}
        for jobs in (tuple(sparring(0)), tuple(sparring(1)), tuple(sparring(0, final=True))):
            self.assertTrue(set(j.seed for j in jobs).isdisjoint(before))
            self.assertTrue(all(j.seed < FINAL_SEED_BASE for j in jobs))
            self.assertEqual(set(j.rtt for j in jobs), set(RTT_RANGES[:3]))
            self.assertTrue(all(a.seed == b.seed and a.side == 0 and b.side == 1 for a, b in zip(jobs[::2], jobs[1::2])))
            before.update(j.seed for j in jobs)

    def test_optional_distillation_has_no_direct_gradient_on_new_heads(self):
        from learning.action_study import FeedForward
        from learning.bedwars_evolving_league import selective_v3
        from learning.bedwars_train import FEATURES, SIZES
        from learning.curriculum_env import HEADS

        teacher = FeedForward(HEADS).requires_grad_(False)
        with torch.no_grad():
            teacher.logits.weight.zero_()
            teacher.logits.bias.zero_()
            teacher.logits.bias[0] = 9
        choose = selective_v3(teacher, .03)
        chosen, loss = choose([dict(stratum="rehearsal", win=True), dict(stratum="rehearsal", win=False),
                               dict(stratum="scripted", win=True)])
        self.assertEqual(chosen, [True, False, False])
        logits = torch.zeros(2, sum(SIZES), requires_grad=True)
        loss(torch.zeros(2, FEATURES), logits).backward()
        self.assertGreater(logits.grad[:, :HEADS[0]].abs().sum().item(), 0)
        self.assertEqual(logits.grad[:, HEADS[0]:].abs().sum().item(), 0)

    def test_evolving_snapshot_matches_across_workers_and_updates_in_place(self):
        from learning.action_study import FeedForward
        from learning.bedwars_mixed import mixed_job
        from learning.bedwars_rollout import Rollouts, policy_snapshot
        from learning.bedwars_train import FEATURES, SIZES
        from learning.curriculum_env import HEADS

        torch.set_num_threads(1)
        with torch.random.fork_rng(devices=[]):
            torch.manual_seed(812)
            learner = FeedForward(SIZES, input_features=FEATURES)
            model = FeedForward(HEADS)
            snapshot = policy_snapshot(learner, (1.,) * len(SIZES))
            rival_a = policy_snapshot(model, (1.,) * len(HEADS))
            with torch.no_grad():
                model.logits.bias[:HEADS[0]].fill_(-100.)
                model.logits.bias[0] = 100.
            rival_b = policy_snapshot(model, (1.,) * len(HEADS))

        def jobs(rng):
            return [mixed_job(rng.randrange(1 << 30), seat, "historical", "ArchiveOne") for seat in (0, 1)]

        results = []
        for workers in (1, 2):
            pool = Rollouts(workers)
            arms = []
            try:
                for archive in (rival_a, rival_b, rival_a):
                    bouts, _ = pool.collect(snapshot, Random(85), jobs, None, lambda: None, cohorts=2,
                                            archived={"ArchiveOne": archive})
                    arms.append([(b.row, [(d.features, d.choices, d.log_prob) for d in b.trajectory]) for b in bouts])
            finally:
                pool.close()
            self.assertEqual(arms[0], arms[2])
            self.assertNotEqual(arms[0], arms[1])
            results.append(arms)
        self.assertEqual(results[0], results[1])
