from random import Random
import unittest

try:
    import torch
except ImportError:
    torch = None


@unittest.skipIf(torch is None, "optional Torch environment")
class RolloutMultiprocessingTests(unittest.TestCase):
    def setUp(self):
        self.previous_threads = torch.get_num_threads()
        torch.set_num_threads(1)
        self.addCleanup(torch.set_num_threads, self.previous_threads)

    def test_snapshot_and_rollout_match_across_worker_counts_and_ppo_updates(self):
        from learning.action_study import FeedForward
        from learning.bedwars_rollout import Rollouts, load_snapshot, policy_snapshot
        from learning.bedwars_train import FEATURES, SIZES
        from learning.curriculum_env import HEADS
        from learning.pilot import optimize

        with torch.random.fork_rng(devices=[]):
            torch.manual_seed(511)
            policy = FeedForward(SIZES, input_features=FEATURES, temperatures=(1.,) * len(SIZES))
            old = FeedForward(HEADS, temperatures=(1.,) * len(HEADS))
            historical = policy_snapshot(old, (1.,) * len(HEADS))
            snapshot = policy_snapshot(policy, (1.,) * len(SIZES))
            with torch.no_grad():
                policy.logits.bias[0] = 100.

            def jobs_for(rng):
                yield rng.randrange(1 << 50), 0, "Fixed", "rehearsal", (75, 75), 40, "still"
                yield rng.randrange(1 << 50), 1, "FrozenV3", "approach", (40, 150), 60, "learner_in"

            results = []
            for workers in (1, 2, 3):
                rng = Random(94)
                torch.manual_seed(711)
                torch_state = torch.get_rng_state()
                rollouts = Rollouts(workers, (historical, historical))
                try:
                    episodes, _ = rollouts.collect(snapshot, rng, jobs_for, 740, lambda: None)
                    self.assertTrue(torch.equal(torch_state, torch.get_rng_state()))
                    # The same persistent workers must load the next snapshot.
                    changed = policy_snapshot(policy, (1.,) * len(SIZES))
                    next_episodes, _ = rollouts.collect(changed, rng, jobs_for, 50, lambda: None)
                    fixed, _ = rollouts.collect(snapshot, rng, jobs_for, None, lambda: None, cohorts=2)
                    self.assertEqual(len(fixed), 4)
                    evaluated = list(rollouts.evaluate(snapshot, list(jobs_for(Random(841))), True, lambda: None))
                finally:
                    rollouts.close()
                expected_rng = Random(94)
                for _ in range((len(episodes) + len(next_episodes) + len(fixed)) // 2):
                    list(jobs_for(expected_rng))
                self.assertEqual(rng.getstate(), expected_rng.getstate())
                self.assertGreater(len(episodes), 2)
                self.assertGreaterEqual(sum(e.ticks for e in episodes), 740)
                self.assertTrue(any(d.choices[0] != 0 for e in episodes for d in e.trajectory))
                self.assertTrue(all(d.choices[0] == 0 for e in next_episodes for d in e.trajectory))

                def scored(bouts):
                    return [(e.row, e.actions, [(d.features, d.choices, d.log_prob, d.value, d.reward, d.active_heads)
                                                for d in e.trajectory]) for e in bouts]

                first = load_snapshot(snapshot).requires_grad_(True)
                optimizer = torch.optim.Adam(first.parameters(), lr=3e-5)
                optimize(first, optimizer, [e.trajectory for e in episodes])
                results.append((scored(episodes), scored(next_episodes), scored(fixed), evaluated,
                                tuple(first.state_dict().values())))
            for result in results[1:]:
                self.assertEqual(result[:-1], results[0][:-1])
                for a, b in zip(result[-1], results[0][-1], strict=True):
                    self.assertTrue(torch.equal(a, b))

    def test_batched_historical_and_packed_transport_preserve_seeded_duels(self):
        from learning.action_study import FeedForward
        from learning.bedwars_mixed import MixedJob
        from learning.bedwars_rollout import Rollouts, policy_snapshot
        from learning.bedwars_train import FEATURES, SIZES
        from learning.league_architecture import LeagueActor

        with torch.random.fork_rng(devices=[]):
            torch.manual_seed(772)
            temps = (1.,) * len(SIZES)
            actor = LeagueActor(SIZES, input_features=FEATURES, temperatures=temps)
            learners = policy_snapshot(actor, temps)
            rivals = {
                "ff": policy_snapshot(FeedForward(SIZES, input_features=FEATURES), temps),
                "conditional": policy_snapshot(LeagueActor(SIZES, input_features=FEATURES, temperatures=temps,
                                                          conditional=True), temps),
            }

            def jobs(rng):
                for i, name in enumerate(("ff", "conditional", "ff", "conditional", "ff", "conditional")):
                    yield MixedJob(rng.randrange(1 << 48), i % 2, name, "historical", "close",
                                   ("diamond", "mixed"), ((12, 28), (0, 20)), 20, tick_limit=36,
                                   rival_sampled=i < 4)

            def collect(workers, batch_rivals, packed):
                pool = Rollouts(workers, batch_rivals=batch_rivals, packed=packed)
                try:
                    episodes, profile = pool.collect(learners, Random(23), jobs, None, lambda: None, cohorts=2,
                                                     archived=rivals, with_critic=True)
                finally:
                    pool.close()
                return [(b.row, b.actions, b.critic_inputs,
                         [(d.features, d.choices, d.log_prob, d.value, d.reward) for d in b.trajectory])
                        for b in episodes], profile

            baseline, _ = collect(1, False, False)
            batched, profile = collect(2, True, True)
            self.assertGreater(profile["rival_decisions"], profile["rival_batches"])
            self.assertEqual(baseline, batched)

    def test_per_duel_sampling_is_independent_of_other_matches(self):
        from learning.action_study import FeedForward
        from learning.bedwars_rollout import SeededCollector
        from learning.bedwars_train import FEATURES, SIZES

        with torch.random.fork_rng(devices=[]):
            torch.manual_seed(175)
            model = FeedForward(SIZES, input_features=FEATURES)
            one = (561, 0, "Max", "rehearsal", (75, 75), 40, "still")
            other = (995, 1, "Easy", "approach", (40, 150), 60, "still")

            def collect(jobs):
                runner = SeededCollector(model, None, lambda: None, False,
                                         training=True, sampled=True)
                return next(m for m in runner.collect(jobs) if m.sample_seed == one[0])

            a, b = collect([one]), collect([other, one])
            self.assertEqual(a.result(), b.result())
            self.assertEqual(a.actions, b.actions)
            self.assertEqual([d.choices for d in a.trajectory], [d.choices for d in b.trajectory])

    def test_mixed_timeout_removes_accumulated_damage_potential(self):
        from unittest.mock import patch

        from learning.bedwars_mixed import MixedJob, POTENTIAL_SCALE
        from learning.bedwars_rollout import DuelMatch
        from learning.pilot_env import scenario
        from physics.duel import DuelAction, EndReason

        def short_scenario(*args, **kwargs):
            return scenario(*args, **dict(kwargs, half_separation=(1.1, 1.1), max_ticks=6))

        job = MixedJob(51, 0, "Max", "anchor", "close", ("diamond", "diamond"),
                       ((0, 0), (0, 0)), yaw=0, potential_scale=POTENTIAL_SCALE)
        with patch("learning.bedwars_rollout.scenario", short_scenario):
            match = DuelMatch(job)
        partial_returns = []
        while match.outcome is None:
            frame = match.scheduler.step(lambda player, tick: DuelAction(
                attack_presses=int(player == 0 and tick == 1)))
            match.finish_tick(frame, shaping=True)
            partial_returns.append(match.reward)
        self.assertEqual(match.outcome.reason, EndReason.TIMEOUT)
        self.assertGreater(match.dealt, 0)
        self.assertEqual(match.received, 0)
        self.assertAlmostEqual(max(partial_returns), POTENTIAL_SCALE * match.dealt / match.initial_total)
        self.assertAlmostEqual(match.reward, -1.)

    def test_league_plan_replaces_only_scripted_bouts_and_preserves_seats(self):
        from collections import Counter
        from dataclasses import replace

        from learning.bedwars_league import COHORTS, SEEDS, head_to_head, panel, training_plan
        from learning.bedwars_mixed import evaluation_jobs

        counts = []
        for self_play in (False, True):
            rng = Random(SEEDS[0])
            batches = []
            for update in range(5):
                plan = training_plan(SEEDS[0], update, self_play=self_play)
                jobs = [job for _ in range(COHORTS) for job in plan(rng)]
                self.assertEqual(Counter(j.side for j in jobs), {0: 24, 1: 24})
                batches.extend(jobs)
            counts.append(batches)
        a, b = counts
        self.assertEqual(Counter(j.stratum for j in a), dict(scripted=144, historical=48, rehearsal=48))
        self.assertEqual(Counter(j.stratum for j in b),
                         {"scripted": 84, "self-play": 60, "historical": 48, "rehearsal": 48})
        for one, other in zip(a, b, strict=True):
            if other.stratum == "self-play":
                self.assertEqual(one.stratum, "scripted")
                self.assertEqual(one, replace(other, stratum="scripted", rival=one.rival))
            else:
                self.assertEqual(one, other)
        final = {j.seed for j in evaluation_jobs(final=True)}
        self.assertTrue(final.isdisjoint(j.seed for jobs in (panel(), head_to_head()) for j in jobs))

    def test_equipment_rehearsal_preserves_matched_health_and_realizes_the_intended_deficit(self):
        from collections import Counter
        from dataclasses import replace

        from learning.bedwars_league import COHORTS, training_plan
        from learning.bedwars_league_equipment import SEEDS, crossplay_jobs, development_panel, equip
        from learning.bedwars_mixed import evaluation_jobs
        from learning.bedwars_rollout import DuelMatch
        from physics.damage import attack_damage

        rng_a, rng_b = Random(SEEDS[0]), Random(SEEDS[0])
        focused = Counter()
        for update in range(5):
            ordinary = training_plan(SEEDS[0], update, self_play=True)
            equipped = training_plan(SEEDS[0], update, self_play=True, focus_rehearsal=equip)
            for _ in range(COHORTS):
                for plain, hard in zip(ordinary(rng_a), equipped(rng_b), strict=True):
                    if hard.equipment_focus is None:
                        self.assertEqual(plain, hard)
                        continue
                    focused[hard.equipment_focus] += 1
                    self.assertEqual(plain.stratum, "rehearsal")
                    self.assertEqual(plain, replace(hard, equipment_focus=None, equipment_override=None))
                    a, b = DuelMatch(plain), DuelMatch(hard)
                    self.assertEqual(a.starting_health, b.starting_health)
                    self.assertEqual(a.rtt, b.rtt)
                    for regular, targeted in zip(a.scheduler.duel.server, b.scheduler.duel.server, strict=True):
                        self.assertEqual(regular.feet, targeted.feet)
                    learner, rival = (b.scheduler.duel.server[p] for p in (hard.side, 1 - hard.side))
                    delta = rival.damage.armor_points - learner.damage.armor_points
                    if hard.equipment_focus == "severe":
                        self.assertGreaterEqual(delta, 7)
                        self.assertLess(attack_damage(learner.weapon), attack_damage(rival.weapon))
                    else:
                        low, high = (1, 3) if hard.equipment_focus == "mild" else (4, 6)
                        self.assertTrue(low <= delta <= high)
                        self.assertEqual(learner.weapon, rival.weapon)
        self.assertEqual(sum(focused.values()), 24)
        self.assertEqual(set(focused), {"mild", "moderate", "severe"})
        final = {j.seed for j in evaluation_jobs(final=True)}
        self.assertTrue(final.isdisjoint(j.seed for jobs in (development_panel(), crossplay_jobs()) for j in jobs))

    def test_current_policy_collects_with_the_same_snapshot_on_one_or_two_workers(self):
        from learning.action_study import FeedForward
        from learning.bedwars_mixed import MixedJob
        from learning.bedwars_rollout import CURRENT, Rollouts, policy_snapshot
        from learning.bedwars_train import FEATURES, SIZES
        from learning.curriculum_env import HEADS

        with torch.random.fork_rng(devices=[]):
            torch.manual_seed(81)
            learner = FeedForward(SIZES, input_features=FEATURES)
            rival = FeedForward(SIZES, input_features=FEATURES)
            with torch.no_grad():
                for tensor in rival.parameters():
                    tensor.zero_()
                # Make the evaluation override take forward, jump and attack actions.
                offsets = (0, *[sum(SIZES[:i]) for i in range(1, len(SIZES))])
                for index in (2, 4, 6):
                    rival.logits.bias[offsets[index] + 1] = 100
            original = policy_snapshot(learner, None)
            override = policy_snapshot(rival, None)
            legacy = policy_snapshot(FeedForward(HEADS), None)
        job = MixedJob(819, 0, CURRENT, "self-play", "close", ("mixed", "diamond"),
                       ((0, 0), (0, 0)), 0, record_behavior=True)
        results = []
        for workers in (1, 2):
            pool = Rollouts(workers)
            try:
                episodes, _ = pool.collect(original, Random(32), lambda _: (job,), None, lambda: None, cohorts=2)
                self.assertEqual(len(episodes), 2)
                self.assertGreater(episodes[0].row["behavior"]["decisions"], 0)
                actual = [(e.row, [(d.choices, d.reward) for d in e.trajectory]) for e in episodes]
                # Run explicit archived-vs-current style evaluation with both snapshot sources.
                normal = list(pool.evaluate(original, (job,), False, lambda: None, rival_snapshot=original))
                changed = list(pool.evaluate(original, (job,), False, lambda: None, rival_snapshot=override))
                self.assertNotEqual(normal, changed)
                reference = list(pool.evaluate(legacy, (job,), False, lambda: None, rival_snapshot=original))
                self.assertEqual(reference[0]["behavior"]["use_held"], 0)
                results.append((actual, normal, changed, reference))
            finally:
                pool.close()
        self.assertEqual(*results)

    def test_benchmark_recommendation_requires_parity_and_two_confirmed_speedups(self):
        from learning.rollout_benchmark import recommendation

        def row(seconds, digest="seeded"):
            return dict(ticks=400, total_seconds=seconds, outcomes={"win": 1}, policy_sha256=digest)

        first = {0: row(4, "legacy"), 1: row(4), 2: row(2.1), 4: row(1.8), 6: row(1.4),
                 8: row(1.3, "diverged")}
        repeat = {0: row(4, "legacy"), 4: row(1.9), 6: row(2.1)}
        verdict = recommendation(first, repeat.__getitem__)
        self.assertEqual(verdict["recommended_workers"], 4)
        self.assertEqual(verdict["rejected"], {2: "below_2x", 6: "confirmation_below_2x",
                                             8: "rollout_or_policy_mismatch"})
        first[4] = row(2.2)
        verdict = recommendation(first, repeat.__getitem__)
        self.assertEqual(verdict["recommended_workers"], 0)
