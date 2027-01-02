import unittest
from math import hypot
from types import SimpleNamespace

from learning.bedwars_terrain_curriculum import TerrainCurriculum, varied_contested_spawns
from learning.knockback_redirect import KnockbackRedirect
from learning.native_rollout import training_setups
from learning.pilot_env import scenario
from learning.terrain_arena import terrain_stage
from physics.duel import DuelAction, TargetingYaw
from physics.movement import ClientMovement, MovementInput
from physics.native_event_wave import Fixture


class ContestedCurriculumTests(unittest.TestCase):
    def test_shift_preserves_rehearsal_and_other_courses_in_distribution(self):
        control = TerrainCurriculum(1, elongated=True)
        contested = TerrainCurriculum(1, elongated=True, varied_contested=True)
        proper = 0
        for seed in range(500):
            job = SimpleNamespace(seed=seed, stratum="rehearsal")
            self.assertEqual(control.course(job), contested.course(job))
            job.stratum = "mixed"
            old, new = control.course(job), contested.course(job)
            self.assertTrue(old == new or (old, new) == ("bounded", "edge"))
            proper += new == "edge"
        self.assertGreater(proper, 85)
        self.assertLess(proper, 165)

    def test_nonzero_momentum_uses_terrain_bearing_and_native_start(self):
        world, _ = terrain_stage(None, "platform")
        for i in range(144):
            spawns, _, _ = varied_contested_spawns(world, i, i % 2)
            clock, _, _ = scenario(i, False, 0, TargetingYaw.BODY, terrain=world, terrain_spawns=spawns,
                                   approach_motion=((.16,0.), (0.,.08)))
            setups = training_setups(clock)
            dx, dz = spawns[1][0]-spawns[0][0], spawns[1][2]-spawns[0][2]
            vx, _, vz = setups[0].movement.velocity
            self.assertGreater(hypot(dx, dz), .6)
            self.assertAlmostEqual((dx*vx+dz*vz)/hypot(dx,dz), .16)
            self.assertTrue(all(p.movement.on_ground for p in setups))
            fixture = Fixture.fight(setups, ((),()), (50_000_000,), world=world)
            self.assertAlmostEqual(fixture.state.local[0].movement().velocity[0], vx)

    def test_redirects_outward_momentum_without_extra_input(self):
        keys = MovementInput(forward=True, jump=True, sprint=True)
        original = DuelAction(keys, 0., 0., attack_presses=1)
        obs = SimpleNamespace(own=SimpleNamespace(yaw=0.,
            movement=ClientMovement((0.,4.,.8),(0.,.1,.35),False)))
        support = lambda x, y, z: z < 1.
        bot = KnockbackRedirect(lambda _: original, support)
        actual = bot.act(obs)
        self.assertTrue(actual.movement.back)
        self.assertFalse(actual.movement.jump)
        self.assertEqual(actual.attack_presses, original.attack_presses)
        self.assertEqual(actual.yaw, original.yaw)
