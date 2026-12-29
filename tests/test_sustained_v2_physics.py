from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from multiprocessing import get_context
import unittest

import torch

from learning.bedwars_train import FEATURES, LR
from learning.combat_space import CombatSpec
from learning.league_sequence_ppo import update
from learning.nextgen_pilot import LEARNED, state_bytes
from learning.nextgen_rollout import Critic
from learning.sustained_v2 import collect, gate_jobs, initialize, new_actor, panel_jobs, training_job


class SustainedV2Test(unittest.TestCase):
    def test_crossed_audit_and_gates_do_not_share_seeds(self):
        jobs = panel_jobs(2)
        cells = Counter((j.band, j.armor, j.rtt) for j in jobs)
        self.assertEqual((len(cells), set(cells.values())), (48, {4}))
        gates = [{j.seed for j in gate_jobs(stage, probe, 32)}
                 for stage in range(3) for probe in (1, 2)]
        self.assertEqual(sum(map(len, gates)), len(set.union(*gates)))
        self.assertFalse(set.union(*gates) & {j.seed for j in jobs})

    def test_league_covers_live_specialists_and_distinct_lineages(self):
        sampled = [training_job((1 << 61) + i, i % 2, 3, "peer", ("archived",)) for i in range(4096)]
        self.assertEqual(Counter(j.side for j in sampled), {0: 2048, 1: 2048})
        self.assertTrue({"P4", "FourRule", "HumanReentry", "self", "peer", "archived",
                         *LEARNED} <= {j.rival for j in sampled})
        count = sum(j.rival in ("self", "peer") for j in sampled)
        self.assertLess(abs(count/len(sampled) - .35), .03)

    def test_self_play_uses_frozen_actor_with_separate_decision_state(self):
        torch.set_num_threads(1)
        spec = CombatSpec(3, 30, 10)
        initialize(spec, {})
        actor = new_actor(spec)
        blob = state_bytes(actor.state_dict())
        jobs = [replace(training_job((1 << 61) + i, i % 2, 0, None, ()),
                        rival="self", tick_limit=20)
                for i in range(4)]
        rows = collect(None, blob, jobs, opponents={"self": None}, training=True)
        for bout in rows:
            self.assertTrue(bout.trajectory)
            self.assertEqual(sum(d.reward for d in bout.trajectory), bout.row["reward"])
            self.assertEqual(len(bout.trajectory), len(bout.critic_inputs))

    def test_three_press_rollout_ppo_parity_and_real_time_budget(self):
        torch.set_num_threads(1)
        spec = CombatSpec(3, 30, 10)
        actor = new_actor(spec)
        with torch.no_grad():
            # Exercise triplets and forced budget masking through the actual scheduler.
            actor.policy.output.bias.split(spec.sizes)[6].copy_(torch.tensor([-12., -12., -12., 12.]))
        initialize(spec, {})
        jobs = [replace(training_job((1 << 61) + i, i % 2, 0, None, ()),
                        stratum="mixed", band="long", armor=("diamond", "diamond"), tick_limit=40)
                for i in range(4)]
        weights = state_bytes(actor.state_dict())
        bouts = collect(None, weights, jobs, training=True, width=2)
        with ProcessPoolExecutor(2, mp_context=get_context("spawn"), initializer=initialize,
                                 initargs=(spec, {})) as pool:
            parallel = collect(pool, weights, jobs, training=True, width=2)
        self.assertEqual(bouts, parallel)
        counts = defaultdict(int)
        for bout in bouts:
            for choice in bout.trajectory:
                counts[choice.choices[6]] += 1
                self.assertTrue(choice.features[-4 + choice.choices[6]])
        self.assertGreater(counts[3], 0)
        self.assertGreater(counts[0], 0)
        critic = Critic(FEATURES)
        stats = update(actor, torch.optim.Adam(actor.parameters(), lr=1e-4), critic,
                       torch.optim.Adam(critic.parameters(), lr=LR), bouts, None, seed=68)
        self.assertLess(stats["parity"], 5e-5)
        self.assertLessEqual(stats["batch_max"]-stats["batch_min"], 1)


if __name__ == "__main__":
    unittest.main()
