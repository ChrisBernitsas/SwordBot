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
        self.compare_fragments(multiscale=False)

    def test_multiscale_fragment_matches_python_trajectory(self):
        self.compare_fragments(multiscale=True)

    def compare_fragments(self, *, multiscale):
        from learning.combat_space import CombatSpec
        from learning.native_pool import ArenaAssignment, FragmentCollector
        from learning.nextgen_rollout import Game, play_cohort
        from learning.sustained_v2 import new_actor

        torch.manual_seed(991)
        from physics.combat_rules import EXPERIMENTAL_HYPIXEL, VANILLA

        # Bidirectional variable delays from the ordinary crossed scenario bank.
        job_fn = self.jobs(4)

        def game(i, episode):
            job = replace(job_fn(i, episode), rtt=((7, 96), (56, 143)))
            caps = ((6, 12, 30)[(i + episode) % 3], (4, 10, 20)[(i + 2*episode) % 3])
            rules = EXPERIMENTAL_HYPIXEL if (i + episode) % 2 else VANILLA
            terrain = {}
            if multiscale:
                from physics.terrain import elongated_platform
                world, spawns = elongated_platform(distance=4, edge_margins=(1.2, 1.8),
                                                   rotated=(i + episode) % 2 == 0)
                terrain = dict(terrain=world, terrain_spawns=spawns,
                               approach_motion=((.12, .08), (-.06, -.05)))
            return Game(job, actor, {}, other=actor, training=True, measure=False, combat_rules=rules, **terrain), caps

        actor = new_actor(CombatSpec(3, 30, history=10))
        if multiscale:
            from learning.terrain_actor import TerrainActor

            actor = TerrainActor(actor, 2, multiscale=True)
            with torch.no_grad():
                actor.multiscale[-1].weight.uniform_(-.1, .1)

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

    def test_wide_cps_distribution_has_declared_weights_and_integer_support(self):
        from collections import Counter
        from random import Random

        from learning.native_pool_league import CPS_BANDS, weighted_cap

        self.assertEqual(CPS_BANDS, ((1,3,5),(4,7,20),(8,11,25),(12,19,30),(20,29,15),(30,30,5)))
        rng = Random(4508)
        counts = Counter(weighted_cap(rng, "wide") for _ in range(30_000))
        self.assertEqual(set(counts), set(range(1, 31)))
        for low, high, weight in CPS_BANDS:
            per_cap = 300 * weight / (high - low + 1)
            for cap in range(low, high + 1):
                self.assertLess(abs(counts[cap] - per_cap), per_cap * .22)

    def test_scripted_cap_masks_taps_in_native_and_reference_games(self):
        from learning.combat_space import CombatInput, CombatSpec
        from learning.native_pool import ArenaAssignment, FragmentCollector
        from learning.nextgen_rollout import Game, play_cohort
        from learning.sustained_v2 import new_actor
        from physics.duel import DuelAction

        actor = new_actor(CombatSpec(3, 30, history=5))
        jobs = self.jobs(2)

        def setup(i, episode, reference=False):
            job = replace(jobs(i, episode), rival="Passive", stratum="mixed", band="close",
                          tick_limit=64, rtt=((5, 20), (15, 45)))
            caps = (1, 3) if i == 0 else (3, 1)
            cap = caps[1-job.side]
            game = Game(job, actor, {}, training=True, measure=False,
                        reference_cps=cap if reference else None)
            game.rival = lambda _: DuelAction(attack_presses=3)
            if reference:
                game.players[job.side].modern = CombatInput(replace(actor.spec, clicks_per_second=caps[job.side]))
            return ArenaAssignment(game, caps, cap_reference=True)

        with FragmentCollector(self.library, actor, 2, setup) as pool:
            native = pool.collect(80)
        for i in range(2):
            expected = []
            for episode in range(80):
                expected.extend(play_cohort([setup(i, episode, reference=True).game])[0].trajectory)
                if len(expected) >= 80:
                    break
            expected = expected[:80]
            torch.testing.assert_close(native.features[i], torch.tensor([d.features for d in expected]),
                                       rtol=1e-6, atol=2e-6)
            torch.testing.assert_close(native.choices[i], torch.tensor([d.choices for d in expected]))
            torch.testing.assert_close(native.rewards[i], torch.tensor([d.reward for d in expected]))

    def test_terrain_episodes_reset_and_match_reference_rewards(self):
        from learning.combat_space import CombatSpec
        from learning.native_pool import ArenaAssignment, FragmentCollector
        from learning.nextgen_rollout import Game, play_cohort
        from learning.sustained_v2 import new_actor
        from physics.terrain import BlockVolume, Terrain, bridge_arena

        bridge = bridge_arena(void_y=-2.)
        obstacle = replace(bridge, blocks=(BlockVolume((0,4,3),(1,6,4)),))
        empty = Terrain(void_y=-2.)
        actor = new_actor(CombatSpec(3,30,history=5))
        job = self.jobs(2)

        def setup(i, episode):
            if episode % 2:
                world, feet = obstacle, ((.5,4.,1.5),(.5,4.,4.5))
            elif i:
                world, feet = bridge, ((.5,4.,2.),(.5,4.,4.3))
            else:
                # Both fall. Different client/link clocks can deliver the lethal reports separately.
                world, feet = empty, ((0.,-1.95,0.),(0.,-1.95,3.))
            return Game(job(i,episode),actor,{},other=actor,training=True,measure=False,
                        sampled=False,terrain=world,terrain_spawns=feet)

        parts = []
        with FragmentCollector(self.library,actor,2,lambda i,e:ArenaAssignment(setup(i,e),(30,30)),
                               sampled=False) as collector:
            for length in (9,13,27):
                parts.append(collector.collect(length))
        for lane in (0,1):
            decisions, outcomes = [], []
            for episode in range(60):
                game = setup(lane,episode)
                result = play_cohort([game])[0]
                decisions.extend(result.trajectory)
                outcomes.append((result.row["seed"],result.row["win"],result.row["timeouts"],
                                 game.outcome.reason.value))
                if len(decisions) > 49:
                    break
            choices = torch.cat([p.choices[lane] for p in parts])
            features = torch.cat([p.features[lane] for p in parts])
            rewards = torch.cat([p.rewards[lane] for p in parts])
            wanted = decisions[:49]
            torch.testing.assert_close(choices,torch.tensor([d.choices for d in wanted]))
            torch.testing.assert_close(features,torch.tensor([d.features for d in wanted]),atol=2e-6,rtol=1e-6)
            torch.testing.assert_close(rewards,torch.tensor([d.reward for d in wanted]))
            actual = {r["seed"]:(r["win"],r["timeouts"]) for p in parts for r in p.completed}
            for seed,win,timeout,_ in outcomes:
                if seed in actual:
                    self.assertEqual(actual[seed],(win,timeout))
            if not lane:
                self.assertTrue(any(reason == "void" for _,_,_,reason in outcomes))

    def test_native_archived_encoding_and_decoding_preserve_trajectories(self):
        from learning.action_study import FeedForward
        from learning.bedwars_rollout import SIZES
        from learning.combat_space import CombatSpec
        from learning.league_architecture import LeagueActor
        from learning.native_pool import ArenaAssignment, FragmentCollector
        from learning.nextgen_rollout import Game
        from learning.sustained_v2 import new_actor
        from physics.native_event_wave import LEGACY_WIDTH

        actor = new_actor(CombatSpec(3,30,history=5))
        opponents = [LeagueActor(SIZES,temperatures=(1.,)*len(SIZES),input_features=LEGACY_WIDTH),
                     LeagueActor(SIZES,temperatures=(1.,)*len(SIZES),input_features=LEGACY_WIDTH,
                                 recurrent=True,conditional=True),
                     FeedForward(SIZES,input_features=LEGACY_WIDTH)]
        opponents[1].memory_out.weight.data.normal_(0.,.05)
        base_job = self.jobs(6)

        def setup(i, episode):
            job = replace(base_job(i,episode),rival="archive",stratum="mixed",hp=((20.,20.),(20.,20.)),
                          rtt=((20,100),(7,40)))
            return ArenaAssignment(Game(job,actor,{"archive":opponents[i%len(opponents)]},training=True,measure=False),(30,30))

        runs = []
        for native in (False,True):
            with FragmentCollector(self.library,actor,6,setup,native_history=native) as pool:
                runs.append([pool.collect(size) for size in (12,24,29)])
        for a,b in zip(*runs,strict=True):
            self.assertEqual(a.completed,b.completed)
            self.assertEqual(a.ticks,b.ticks)
            for key in ("choices","features","critic_inputs","log_probs","terminal","bootstrap","next_features"):
                torch.testing.assert_close(getattr(a,key),getattr(b,key),atol=0.,rtol=0.)

    def test_terrain_observations_and_administrative_bootstrap(self):
        from learning.bedwars_train import FEATURES
        from learning.combat_space import CombatSpec
        from learning.league_critic import critic_features
        from learning.league_sequence_ppo import fragment_credit, update_fragment
        from learning.native_pool import ArenaAssignment, FragmentCollector
        from learning.nextgen_rollout import Critic, Game, play_cohort
        from learning.sustained_v2 import new_actor
        from learning.terrain_actor import TerrainActor, combat_width
        from physics.duel import EndReason
        from physics.terrain import BlockVolume, bridge_arena

        base = new_actor(CombatSpec(3,30,history=2))
        actor = TerrainActor(base, radius=1)
        world = replace(bridge_arena(),blocks=(BlockVolume((0,4,3),(1,6,4)),))
        job = self.jobs(2)

        def game(i, e):
            return Game(job(i,e),actor,{},other=base,sampled=False,training=True,measure=False,
                        administrative_limit=True,terrain=world,
                        terrain_spawns=((.5,4.,.5),(.5,4.,5.5)))

        # Neutral actions hold both players safely away from the hole and wall.
        with torch.no_grad():
            from learning.combat_space import YAW_COUNTS, PITCH_COUNTS

            for model in (base,actor):
                model.policy.output.weight.zero_()
                model.policy.output.bias.fill_(-10.)
                for head, choice in zip(model.policy.output.bias.split(model.heads),
                        (YAW_COUNTS.index(0),PITCH_COUNTS.index(0),0,0,0,0,0,0,0),strict=True):
                    head[choice] = 10.
        with FragmentCollector(self.library,actor,2,lambda i,e:ArenaAssignment(game(i,e),(30,30)),
                               sampled=False) as pool:
            fragment = pool.collect(48)
        starts = []
        for i in (0,1):
            g = game(i,0)
            other = play_cohort([g])[0]
            self.assertIs(g.outcome.reason,EndReason.TRUNCATED)
            n = len(other.trajectory)
            expected = torch.tensor([d.features for d in other.trajectory])
            torch.testing.assert_close(fragment.features[i,:n],expected,rtol=1e-6,atol=2e-6)
            left = actor.given(expected,None)
            right = base.given(expected[:,:combat_width(base.spec)],None)
            for a,b in zip(left,right,strict=True):
                torch.testing.assert_close(a,b,rtol=0,atol=0)
            self.assertTrue(fragment.terminal[i,n-1])
            self.assertEqual(fragment.rewards[i,n-1].item(),0.)
            cutoff = next(row for row in fragment.truncations if row[:2] == (i,n-1))
            client = g.players[g.player]
            feedback = replace(g.scheduler.feedback(g.player),time_ns=g.scheduler._next_server-g.scheduler._server_clock.period_ns)
            expected_cut = client.encode(g.scheduler.observe(g.player),feedback)
            torch.testing.assert_close(cutoff[2],torch.tensor(expected_cut),rtol=1e-6,atol=2e-6)
            torch.testing.assert_close(cutoff[3],torch.tensor(critic_features(g)),rtol=1e-6,atol=2e-6)
            starts.append(n)
        self.assertTrue(all(r.get("truncated") and not r["timeouts"] for r in fragment.completed))
        values = torch.zeros_like(fragment.rewards)
        cuts = values.clone()
        cuts[0,starts[0]-1] = .5
        advantage = fragment_credit(fragment.rewards,fragment.terminal,values,torch.tensor([9.,9.]),.95,cuts)
        self.assertAlmostEqual(advantage[starts[0]-1].item(),.5)
        self.assertAlmostEqual(advantage[starts[0]-2].item(),.475)
        critic = Critic(FEATURES)
        fit = update_fragment(actor,torch.optim.Adam(actor.parameters()),critic,
                              torch.optim.Adam(critic.parameters()),fragment,seed=35)
        self.assertLess(fit["parity"],5e-5)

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
