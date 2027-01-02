from collections import Counter
from dataclasses import asdict
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json
import unittest

import torch

from learning.bedwars_terrain_curriculum import TerrainCurriculum, long_course, narrow_course
from learning.elongated_overnight import Progress, assess
from learning.resident_league_v2 import resident_source


class ElongatedOvernightTest(unittest.TestCase):
    def test_sampling_and_spawn_geometry(self):
        layouts = set()
        counts = [Counter() for _ in range(3)]
        for i in Random(175).sample(range(100000),1000):
            world, positions = long_course(i)
            self.assertEqual(world.void_y,world.height-2)
            for pos in positions:
                self.assertTrue(world.move(pos,(0,-.05,0)).clipped_y)
            floor = world.platforms[0]
            layouts.add(tuple(sorted((floor.x_max-floor.x_min,floor.z_max-floor.z_min))))
            for stage in range(1,4):
                curriculum = TerrainCurriculum(stage=stage,elongated=True)
                self.assertEqual(curriculum.course(SimpleNamespace(seed=i,stratum="rehearsal")),"rehearsal")
                counts[stage-1][curriculum.course(SimpleNamespace(seed=i,stratum="script"))] += 1
        self.assertEqual(layouts,{(8,32),(10,48),(12,60),(16,40)})
        self.assertEqual(counts[0]["ledge"],0)
        self.assertEqual(counts[1]["narrow"],0)
        self.assertGreater(counts[1]["ledge"],0)
        self.assertGreater(counts[2]["narrow"],0)
        self.assertEqual(narrow_course(0)[0].void_y,2.)

    def test_pilot_holds_and_progresses_independently(self):
        a, b = Progress(), Progress()
        success = {"continue":True,"advance":True,"quality":2.}
        failure = {"continue":False,"advance":False,"quality":1.}
        self.assertEqual(a.update(failure,pilot=True),"pilot-gate-failed")
        self.assertEqual(b.update(success,pilot=True),"hold")
        restored = Progress(**asdict(b))
        self.assertEqual(restored.update(success),"advance")
        self.assertEqual((a.active,a.stage,restored.active,restored.stage),(False,1,True,2))
        self.assertEqual(restored.update(failure),"below-working-gate")
        self.assertEqual(restored.update(success),"hold")
        self.assertEqual(restored.update(success),"advance")
        self.assertEqual(restored.stage,3)

    def test_stagnation_is_per_lineage_and_requires_four_misses(self):
        state = Progress()
        row = {"continue":True,"advance":False,"quality":1.}
        self.assertEqual(state.update(row,pilot=True),"hold")
        for _ in range(3):
            self.assertEqual(state.update(row),"hold")
        self.assertEqual(state.update(row),"stagnation")
        self.assertFalse(state.active)

    def test_pilot_gain_does_not_bypass_retention_or_unlock_ledges(self):
        court = dict(bouts=96, own_void_no_recent_melee=2, score=.6)
        reference = dict(flat=dict(score=.65,damage_per_click=1.), pursuit=dict(rate=.75),
                         single=dict(passes=True), repeated=dict(passes=False,n=70,rate=.4),
                         edge=dict(court,repeat_pressure=36,survived_repeat=19))
        reference.update({c:court for c in ("platform","elongated","wide-bridge","bridge_30")})
        current = dict(reference,pursuit=dict(rate=.80))
        retention = {"passes":True,"caps":{30:0.},"low_delta":0.}
        result = assess(current,reference,retention,1)
        self.assertTrue(result["continue"])
        self.assertFalse(result["advance"])
        self.assertFalse(assess(current,reference,dict(retention,caps={30:-.06}),1)["continue"])
        self.assertFalse(assess(reference,reference,retention,1)["continue"])

    def test_read_interrupted_checkpoint_with_frozen_lineage(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"archive").mkdir()
            (root/"config.json").write_text(json.dumps(dict(source=tmp,initial_ticks=dict(A=10,B=20))))
            (root/"progress.jsonl").write_text(
                '{"kind":"update","lineage":"B","iteration":4,"ticks":80}\n'
                '{"kind":"update","lineage":"B","iteration":5,"ticks":90}\n{')
            bundle = dict(iteration=4,lineages=[dict(ticks=10),dict(ticks=80)],published={"past":"/past.pt"})
            torch.save(bundle,root/"archive/round-00004.pt")
            states, archive, paths = resident_source(root,root,allow_interrupted=True)
            self.assertEqual(states,bundle["lineages"])
            self.assertEqual(archive,{"past":Path("/past.pt")})
            self.assertTrue(all(path.stem == "round-00004" for path in paths))
            with self.assertRaises(ValueError):
                resident_source(root,root)
