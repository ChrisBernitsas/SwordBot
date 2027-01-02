import os
import struct
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from physics.terrain import BlockVolume, Platform, Terrain, elongated_platform
from physics.terrain_observation import ANCHOR_WIDTH, MULTISCALE_WIDTH, multiscale_support


class MultiscaleTests(unittest.TestCase):
    def test_edge_far_and_missing(self):
        terrain, _ = elongated_platform()
        row = multiscale_support(terrain, (-5.5, 64., 0.), None, loaded=lambda x,z: x >= -6)
        self.assertEqual(len(row), MULTISCALE_WIDTH)
        self.assertEqual(row[:4], (1., 1., 1., 0.))
        self.assertEqual(row[4:7], (1., 0., 0.))  # north through horizon
        self.assertEqual(row[4+30:4+33], (1., 0., 0.))  # north at 64, known empty
        self.assertEqual(row[4+6*33:7+6*33], (1/16, 0., 1.))  # west unknown at first step
        self.assertEqual(row[ANCHOR_WIDTH:], (0.,) * ANCHOR_WIDTH)
        full = multiscale_support(terrain, (-5.5, 64., 0.), (5.5, 64., 2.))
        self.assertEqual(full[4+6*33:7+6*33], (1/16, 1., 0.))
        self.assertEqual(full[ANCHOR_WIDTH+4+2*33:ANCHOR_WIDTH+7+2*33], (1/16, 1., 0.))

    @unittest.skipUnless(os.getenv("SWORDBOT_JAVA_TEST_CLASSES"), "requires test.sh Java classes")
    def test_java_unknown_elevation_and_replacement(self):
        rows = [((-1.2,4.,-.1),(4.2,7.8,-3.4),-9,7),
                ((-1.2,4.,-.1),(4.2,7.8,-3.4),-9,4),
                ((.1,5.,15.),None,-1,4)]
        encoded = [struct.pack(">i", len(rows))]
        expected = []
        for own, remote, boundary, raised in rows:
            encoded.append(struct.pack(">3d?", *own, remote is not None))
            if remote is not None:
                encoded.append(struct.pack(">3d", *remote))
            encoded.append(struct.pack(">2i", boundary, raised))
            terrain = Terrain(4, (Platform(-128,-50,12,50),),
                              blocks=(BlockVolume((2,0,-5),(6,raised,0)),))
            expected.append(multiscale_support(terrain, own, remote, loaded=lambda x,z: x >= boundary))
        result = subprocess.check_output(["java", "-cp", os.environ["SWORDBOT_JAVA_TEST_CLASSES"],
                                          "com.example.TerrainSupportFixture"], input=b"".join(encoded))
        self.assertEqual(list(struct.iter_unpack(f">{MULTISCALE_WIDTH}f", result)), expected)

    def test_neutral_migration_update_and_restore(self):
        import torch
        from diagnostics.sustained_policy import export
        from learning.combat_space import CombatSpec
        from learning.native_pool_league import hydrate_weights
        from learning.sustained_v2 import Lineage, Critic, FEATURES
        from learning.terrain_actor import attach_multiscale, attach_terrain, combat_width, terrain_manifest

        spec = CombatSpec(3, 30, 10)
        learner = Lineage(72, spec, Critic(FEATURES).state_dict(), 1, 1, 1)
        attach_terrain(learner, 2)
        width = combat_width(spec)
        rows = torch.randn(4, width + learner.actor.voxels)
        rows[:, width-4:width] = torch.tensor([[1, 1, 0, 0]])
        with torch.no_grad():
            learner.actor.residual[-1].weight.uniform_(-.1,.1)
        def train(items):
            learner.opt.zero_grad()
            sum(head[..., 0].mean() for head in learner.actor.given(items,None)).backward()
            learner.opt.step()
        train(rows)
        before = learner.actor.given(rows, None)
        moments = dict(learner.opt.state)
        attach_multiscale(learner)
        combined = torch.cat((rows, torch.rand(4, MULTISCALE_WIDTH)), -1)
        after = learner.actor.given(combined, None)
        self.assertTrue(all(torch.equal(a,b) for a,b in zip(before,after)))
        self.assertTrue(all(learner.opt.state[p] is state for p,state in moments.items()))
        train(combined)
        self.assertGreater(torch.count_nonzero(learner.actor.multiscale[-1].weight).item(), 0)
        state = terrain_manifest(learner.state(), learner.actor)
        restored = Lineage(72, spec, state["critic"], 1, 1, 1)
        attach_terrain(restored, 2)
        attach_multiscale(restored)
        restored.restore(state)
        actor = hydrate_weights(state, spec)
        for other in (actor, restored.actor):
            self.assertTrue(all(torch.equal(a,b) for a,b in zip(learner.actor.given(combined,None),
                                                               other.given(combined,None))))
        self.assertEqual(len(restored.opt.state), len(learner.opt.state))
        with TemporaryDirectory() as directory:
            path = Path(directory) / "actor.pt"
            torch.save(state, path)
            self.assertIn(b"TRN2", export(path))
