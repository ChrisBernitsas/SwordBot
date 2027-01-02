import importlib.util
import os
from math import floor
from pathlib import Path
from random import Random
import struct
import subprocess
from tempfile import TemporaryDirectory
import unittest

from diagnostics.round_latency import milliseconds


class LocalLatencyTests(unittest.IsolatedAsyncioTestCase):
    async def test_fifo_transport_delays_without_serial_per_chunk_delay(self):
        import asyncio
        from diagnostics.round_latency import pipe

        class Reader:
            def __init__(self):
                self.chunks = iter((b"a", b"b", b""))

            async def read(self, _):
                return next(self.chunks)

        class Writer:
            def __init__(self):
                self.rows = []

            def write(self, chunk):
                self.rows.append((asyncio.get_running_loop().time(), chunk))

            async def drain(self):
                pass

            def can_write_eof(self):
                return False

        writer = Writer()
        start = asyncio.get_running_loop().time()
        delays = iter((.030, 0., 0.))
        await pipe(Reader(), writer, lambda: next(delays))
        self.assertEqual([chunk for _, chunk in writer.rows], [b"a", b"b"])
        self.assertGreaterEqual(writer.rows[0][0] - start, .029)
        self.assertLess(writer.rows[1][0] - writer.rows[0][0], .025)


@unittest.skipUnless(os.getenv("SWORDBOT_JAVA_TEST_CLASSES") and importlib.util.find_spec("torch"),
                     "requires test.sh's compiled Java fixture and Torch")
class LiveSustainedParityTests(unittest.TestCase):
    def test_export_rollout_features_logits_and_actions(self):
        for cps in (4, 6, 8, 10, 12, 15, 20, 30):
            with self.subTest(cps=cps):
                check_parity(cps=cps)


    def test_export_multiscale_residual(self):
        self.terrain_parity(multiscale=True)

    def test_export_terrain_residual(self):
        self.terrain_parity(multiscale=False)

    def terrain_parity(self, *, multiscale):
        import torch
        from learning.combat_space import CombatSpec
        from learning.sustained_v2 import new_actor
        from learning.terrain_actor import TerrainActor, terrain_manifest

        spec = CombatSpec(3,30,10)
        with torch.random.fork_rng(devices=[]), TemporaryDirectory() as directory:
            torch.manual_seed(2501)
            actor = TerrainActor(new_actor(spec), 2, multiscale=multiscale)
            with torch.no_grad():
                actor.residual[-1].weight.uniform_(-.1,.1)
                actor.residual[-1].bias.uniform_(-.1,.1)
                if multiscale:
                    actor.multiscale[-1].weight.uniform_(-.1,.1)
                    actor.multiscale[-1].bias.uniform_(-.1,.1)
            checkpoint = Path(directory)/"terrain-test.pt"
            torch.save(terrain_manifest(dict(schema=spec.manifest(),actor=actor.state_dict()),actor),checkpoint)
            check_parity(checkpoint,cps=12)


def check_parity(checkpoint=None, *, cps=30):
    import torch
    from diagnostics.sustained_policy import export
    from learning.combat_space import CombatSpec, CURRENT_FIELDS, PITCH_COUNTS
    from learning.nextgen_rollout import Game
    from learning.native_pool_league import hydrate_weights
    from physics.terrain import bridge_arena
    from physics.movement import FlatGround
    from learning.bedwars_terrain_curriculum import wide_ledge
    from learning.sustained_v2 import new_actor, scenario_job
    from physics._math import float32

    export_spec = CombatSpec(3, 30, 10)
    spec = CombatSpec(3, cps, 10)
    torch.set_num_threads(1)
    torch.manual_seed(53070)
    model = (new_actor(spec) if checkpoint is None else
             hydrate_weights(torch.load(checkpoint,map_location="cpu",weights_only=True),None)).eval()
    model.spec = spec
    voxels = getattr(model,"voxels",0)
    current_count = len(CURRENT_FIELDS)
    mask_count = spec.sizes[6]
    rng = Random(118387)
    data, expected = [], []
    for seed in (201, 515, 809):
        job = scenario_job(seed, 0, "Max", rng=Random(seed))
        terrain = bridge_arena(width=4) if voxels else None
        spawns = ((.5,4.,-1.),(.5,4.,9.)) if voxels else None
        if voxels and seed == 515:
            terrain, spawns = wide_ledge(2)
        elif voxels and seed == 809:
            terrain, spawns = None, None
        game = Game(job, model, {},terrain=terrain,terrain_spawns=spawns)
        previous = None
        while (item := game.advance()) is not None:
            player, obs, client, features = item
            event = game.scheduler.feedback(player)
            with torch.no_grad():
                visible = torch.tensor(features)
                logits = torch.cat(model.given(visible, None))
            draws = [rng.random() for _ in spec.sizes]
            choices = []
            for head, draw in zip(logits.split(spec.sizes), draws, strict=True):
                if len(data) % 2:
                    choices.append(head.argmax().item())
                else:
                    cdf = head.double().softmax(-1).cumsum(-1).tolist()
                    choices.append(next((i for i, threshold in enumerate(cdf) if draw < threshold), len(cdf)-1))
            remote, own = obs.opponent, obs.own
            rel = tuple(b-a for a, b in zip(own.movement.position, remote.feet))
            if previous is None:
                delta = (0., 0., 0.)
            else:
                delta = tuple(b-a for a, b in zip(previous, remote.feet))
            is_reset = previous is None
            previous = remote.feet
            pose = (*rel, *own.movement.velocity, *delta, own.yaw, remote.yaw,
                    own.yaw if remote.head_yaw is None else remote.head_yaw)
            current = client.modern.pending[2]
            data.append(struct.pack(f">?q{current_count + 12 + len(spec.sizes)}d2f", is_reset, event.time_ns,
                                    *current, *pose, *draws, own.pitch,
                                    max(-90., min(90., float32(own.pitch + PITCH_COUNTS[choices[1]] * .15)))))
            end = visible.numel()-voxels
            combat = visible[end-mask_count-spec.features:end-mask_count]
            if voxels:
                patch = visible[end:]
                radius = model.terrain_radius
                feet = own.movement.position
                x, y, z = map(floor, feet)
                world = game.scheduler.duel._world
                # Send an independent X/Z/Y cell buffer to the Java sampler.
                # The policy is expected to encode it in Y/Z/X order.
                cells = bytes(1 + int(
                    cy < world.height if isinstance(world, FlatGround) else world.solid_cell(cx, cy, cz))
                    for cx in range(x-radius, x+radius+1)
                    for cz in range(z-radius, z+radius+1)
                    for cy in range(y-2, y+3))
                data[-1] += struct.pack(">3d", *feet) + cells
                if model.multiscale is not None:
                    boxes = (((-30000, -30000, -30000, 30000, world.height, 30000),)
                             if isinstance(world, FlatGround) else
                             tuple((*box.minimum, *box.maximum) for box in world.solids))
                    data[-1] += struct.pack(">3di", *remote.feet, len(boxes))
                    data[-1] += b"".join(struct.pack(">6i", *box) for box in boxes)
                combat = torch.cat((combat,patch))
            expected.append((combat,logits,choices))
            game.submit(player, obs, client, features, tuple(choices), 0.)
    with TemporaryDirectory() as directory:
        path = Path(directory)
        if checkpoint is None:
            checkpoint = path / "fixture.pt"
            torch.save(dict(schema=export_spec.manifest(), actor=model.state_dict()), checkpoint)
        (path / "policy.bin").write_bytes(export(checkpoint))
        (path / "input.bin").write_bytes(struct.pack(">i", len(data)) + b"".join(data))
        output = subprocess.check_output(["java", "-cp", os.environ["SWORDBOT_JAVA_TEST_CLASSES"],
                                          "com.example.V2PolicyFixture", str(path / "policy.bin"), str(path / "input.bin"),
                                          str(cps)])
    width = spec.features + voxels
    layout = struct.Struct(f">{width + sum(spec.sizes)}f{len(spec.sizes)}i")
    worst_features = worst_logits = 0.
    for (visible, logits, choices), row in zip(expected, layout.iter_unpack(output), strict=True):
        actual = torch.tensor(row[:-len(spec.sizes)])
        worst_features = max(worst_features, (actual[:width] - visible).abs().max().item())
        worst_logits = max(worst_logits, (actual[width:] - logits).abs().max().item())
        if list(row[-len(spec.sizes):]) != choices:
            raise AssertionError("Python and Java decoded different actions")
    if worst_features > 2e-6 or worst_logits > 3e-5:
        raise AssertionError((worst_features, worst_logits))
    print(f"V2 policy parity at {cps} CPS: {len(expected)} decisions, feature max {worst_features:.3g}, logit max {worst_logits:.3g}")


if __name__ == "__main__":
    import sys
    for cps in (4, 6, 8, 10, 12, 15, 20, 30):
        check_parity(Path(sys.argv[1]), cps=cps)
