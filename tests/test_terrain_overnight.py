import unittest

from collections import Counter
from dataclasses import replace

from learning.bedwars_terrain_curriculum import TerrainCurriculum
from learning.combat_stage1_review import CAPS, RIVALS
from learning.native_pool_league import mixed_league_job
from learning.terrain_overnight import GateState, PATIENCE, course_check, recovery_check, retention_check


def metric(passes=True):
    return dict(passes=passes, retention=dict(passes=passes,low_delta=0),
                single=dict(passes=True,rate=1), repeated=dict(passes=True,rate=1),
                courses=dict(platform=dict(passes=True,score=.7)))


class TerrainOvernightTest(unittest.TestCase):
    def test_independent_contested_stages_only_b_gets_wide_ledges(self):
        a = TerrainCurriculum(1,1800,True,3,edge_mix="contested")
        b = replace(a,stage=2)
        ledges = 0
        for seed in range(500):
            job = replace(mixed_league_job(seed,0,()),stratum="current")
            self.assertNotEqual(a.course(job),"ledge")
            if b.course(job) != "ledge":
                continue
            ledges += 1
            configured, settings = b(job)
            self.assertEqual(configured.tick_limit,1800)
            world, spawns = settings["terrain"],settings["terrain_spawns"]
            bridge = world.platforms[1]
            self.assertIn(bridge.x_max-bridge.x_min,(4,5,6))
            self.assertEqual(spawns[1][1]-spawns[0][1],1)
            for x,y,z in spawns:
                self.assertTrue(world.solid_cell(int(x//1),int(y)-1,int(z//1)))
        self.assertGreater(ledges,10)

    def test_both_lineages_must_pass_twice_and_failure_breaks_streak(self):
        gate = GateState(1,10)
        passed = {"A":metric(),"B":metric()}
        self.assertEqual(gate.update(passed),"hold")
        self.assertEqual(gate.update(dict(passed,B=metric(False))),"more-rehearsal")
        self.assertEqual((gate.stage,gate.rehearsal,gate.streak),(1,15,0))
        for stage in (2,3):
            self.assertEqual(gate.update(passed),"hold")
            self.assertEqual(gate.update(passed),"advance")
            self.assertEqual(gate.stage,stage)
        self.assertEqual(gate.update(passed),"hold")
        self.assertEqual(gate.update(passed),"hold")
        self.assertEqual(gate.stage,3)

    def test_rehearsal_is_bounded_and_stagnation_stops(self):
        gate = GateState(1,10)
        failed = {"A":metric(False),"B":metric(False)}
        self.assertEqual(gate.update(failed),"more-rehearsal")
        self.assertEqual(gate.update(failed),"more-rehearsal")
        for _ in range(PATIENCE-2):
            self.assertEqual(gate.update(failed),"hold")
        self.assertEqual(gate.update(failed),"stagnation")
        self.assertEqual((gate.stage,gate.rehearsal),(1,20))
        for seed in range(250):
            normal = mixed_league_job(seed,0,(),rehearsal=10).stratum
            more = mixed_league_job(seed,0,(),rehearsal=20).stratum
            # Current self/peer alone donates mass. Archive, specialty and
            # scripted categories keep their shares but can move to new seeds.
            self.assertIn(normal,("current","archive","specialist","script","rehearsal"))
            if normal == "rehearsal":
                self.assertEqual(more,"rehearsal")

    def test_calibration_and_sample_requirements(self):
        rows = [dict(label=name,repeat=True,trial=i,side=0,
                     void=name=="idle",recovered=name=="inward" or i<15)
                for i in range(25) for name in ("idle","inward","A")]
        self.assertFalse(recovery_check(rows,"A",False)["passes"])
        self.assertTrue(recovery_check(rows,"A",True)["passes"])
        self.assertFalse(recovery_check([r for r in rows if r["trial"]<23],"A",True)["passes"])
        self.assertFalse(recovery_check([r for r in rows if r["label"]!="inward" or r["trial"]<15],"A",True)["passes"])

    def test_failed_single_low_cap_blocks_advancement(self):
        original = [dict(cap=cap,rival=rival,outcome="win")
                    for cap in CAPS for rival in RIVALS for _ in range(24)]
        candidate = [dict(row,outcome="loss") if i<9 else row for i,row in enumerate(original)]
        check = retention_check(candidate,original)
        self.assertGreater(check["low_delta"],-.05)
        self.assertFalse(check["passes"])

    def test_course_gate_counts_voids_and_scores(self):
        original = [dict(outcome="win",stats={})]*96
        good = [dict(outcome="win",stats={})]*92
        void = dict(outcome="loss",stats={"own_void":1,"own_void_no_recent_melee":1})
        self.assertTrue(course_check(good+[void]*4,original,"platform")["passes"])
        self.assertFalse(course_check(good+[void]*5,original,"platform")["passes"])
        self.assertFalse(course_check(good,original,"bridge")["passes"])
        self.assertTrue(course_check(good+[void]*4,[],"bridge")["passes"])


    def test_matched_edge_assignment_preserves_kits_and_rehearsal(self):
        center = TerrainCurriculum(1,1800,True,edge_mix="centered")
        edge = replace(center,edge_mix="contested")
        for_mode = Counter()
        for seed in range(500):
            job = replace(mixed_league_job(seed,seed%2,()),stratum="current")
            c_job, c = center(job)
            e_job, e = edge(job)
            self.assertEqual(c_job,e_job)
            self.assertEqual(c["loadouts"],e["loadouts"])
            self.assertEqual(c["terrain"],e["terrain"])
            if c["terrain_spawns"] != e["terrain_spawns"]:
                for_mode["contested"] += 1
                world = e["terrain"]
                for x,y,z in e["terrain_spawns"]:
                    self.assertTrue(world.solid_cell(int(x//1),int(y)-1,int(z//1)))
            if len(e["terrain"].platforms) == 3:
                for_mode["bridge"] += 1
                bridge = e["terrain"].platforms[1]
                self.assertIn(bridge.x_max-bridge.x_min,(4,5,6))
            rehearsal = replace(job,stratum="rehearsal")
            self.assertEqual(edge(rehearsal),(rehearsal,{}))
        self.assertGreater(for_mode["contested"],50)
        self.assertGreater(for_mode["bridge"],10)
