from pathlib import Path
from random import Random
import shutil
from tempfile import TemporaryDirectory
import unittest

from learning.combat_space import relative_features
from physics.native_combat_observation import SpatialBatch
from physics.duel import PlayerSetup
from physics.event_wave_benchmark import differential
from physics.movement import ClientMovement, FlatGround, MovementInput, apply_velocity_packet, step_movement
from physics.native_event_wave import Command, EventWave, Fixture, WaveInputs, WaveStage, build, initial_state


@unittest.skipUnless(shutil.which("c++"), "native prototype requires a C++ compiler")
class NativeWaveTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = TemporaryDirectory()
        cls.addClassCleanup(cls.directory.cleanup)
        cls.library = build(Path(cls.directory.name) / "wave.so")

    def test_native_v2_spatial_prefix(self):
        batch = SpatialBatch(self.library, 64)
        rng = Random(889)
        for i in range(batch.capacity):
            batch.inputs[i][:] = (0.,) * 12 if i == 0 else tuple(rng.uniform(-720., 720.) for _ in range(12))
        output = batch.run(batch.capacity)
        for i, row in enumerate(batch.inputs):
            for a, b in zip(output[i], relative_features(row), strict=True):
                self.assertAlmostEqual(a, b, places=11)
        with self.assertRaises(ValueError):
            batch.run(batch.capacity + 1)

    def test_order_and_movement_match_python(self):
        counts = differential(self.library, arenas=8, ticks=48)
        self.assertEqual(counts["server_waves"], 384)
        self.assertGreater(counts["client_steps"], counts["server_waves"])
        self.assertGreater(counts["packet_stages"], counts["client_steps"] * 3)

    def test_receipts_wait_for_frame_and_apply_before_catchup(self):
        first = ClientMovement((0., 4., 0.), (0., -.0784, 0.), True, sprint_ticks=17)
        other = ClientMovement((3., 4., 0.), (0., -.0784, 0.), True)
        state = initial_state((PlayerSetup(first), PlayerSetup(other)))
        sprint = Command.input(MovementInput(forward=True, sprint=True), -135.5)
        block_sneak = Command.input(MovementInput(forward=True, right=True, sneak=True), 25., using_item=True)
        fixture = Fixture(state, (((0, (sprint,)), (10, ()), (23, (block_sneak, sprint))), ()),
                          (0, 15, 23), outbound=(21, 0),
                          impulses=((4, (800, 3200, 55), 0), (6, (-950, 1000, 700), 0)))
        initial = step_movement(first, sprint.controls(), FlatGround(4), yaw=sprint.yaw)
        assigned = apply_velocity_packet(initial, (-950, 1000, 700))
        second = step_movement(assigned, block_sneak.controls(), FlatGround(4), yaw=25., using_item=True)
        third = step_movement(second, sprint.controls(), FlatGround(4), yaw=sprint.yaw)
        with EventWave(self.library, WaveInputs((fixture,))) as wave:
            self.assertEqual(wave.advance(2, trace=True), 2)
            trace = wave.trace()
            self.assertEqual([e.time for e in trace if e.stage == WaveStage.APPLIED], [10, 10])
            self.assertEqual(wave.states()[0].local[0].movement(), assigned)
            self.assertEqual(wave.advance(1, trace=True), 1)
            self.assertEqual([e.state.local[0].movement() for e in wave.trace() if e.stage == WaveStage.CLIENT_TICK],
                             [second, third])
            self.assertEqual(wave.advance(1), 0)
        with EventWave(self.library, WaveInputs((fixture,))) as wave:
            count, requests = wave.ready(3)
            self.assertEqual((count, requests[0].player), (1, 0))
            with self.assertRaises(RuntimeError):
                wave.advance(1)
            with self.assertRaises(RuntimeError):
                wave.ready(3)
            actions = (Command * 1)(Command(float("nan"), 0., 0))
            with self.assertRaises(ValueError):
                wave.submit(actions)
            actions[0] = sprint
            wave.submit(actions)
            count, requests = wave.ready(3)
            self.assertEqual((count, requests[0].local.movement()), (1, assigned))
            actions[0] = block_sneak
            wave.submit(actions)
            count, requests = wave.ready(3)
            self.assertEqual((count, requests[0].local.movement()), (1, second))
            actions[0] = sprint
            wave.submit(actions)
            self.assertEqual(wave.ready(3)[0], 0)
            self.assertEqual(wave.states()[0].local[0].movement(), third)


if __name__ == "__main__":
    unittest.main()
