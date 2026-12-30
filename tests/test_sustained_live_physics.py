import importlib.util
import os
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


def check_parity(checkpoint=None, *, cps=30):
    import torch
    from diagnostics.sustained_policy import export
    from learning.combat_space import CombatSpec, CURRENT_FIELDS, PITCH_COUNTS
    from learning.nextgen_rollout import Actor, Game
    from learning.sustained_v2 import new_actor, scenario_job
    from physics._math import float32

    export_spec = CombatSpec(3, 30, 10)
    spec = CombatSpec(3, cps, 10)
    torch.set_num_threads(1)
    torch.manual_seed(53070)
    model = new_actor(spec).eval() if checkpoint is None else Actor("D", None, spec=spec, allow_multi_tap=True).eval()
    if checkpoint is not None:
        model.load_state_dict(torch.load(checkpoint, map_location="cpu", weights_only=True)["actor"])
    current_count = len(CURRENT_FIELDS)
    mask_count = spec.sizes[6]
    rng = Random(118387)
    data, expected = [], []
    for seed in (201, 515, 809):
        job = scenario_job(seed, 0, "Max", rng=Random(seed))
        game = Game(job, model, {})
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
            expected.append((visible[-mask_count-spec.features:-mask_count], logits, choices))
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
    layout = struct.Struct(f">{spec.features + sum(spec.sizes)}f{len(spec.sizes)}i")
    worst_features = worst_logits = 0.
    for (visible, logits, choices), row in zip(expected, layout.iter_unpack(output), strict=True):
        actual = torch.tensor(row[:-len(spec.sizes)])
        worst_features = max(worst_features, (actual[:spec.features] - visible).abs().max().item())
        worst_logits = max(worst_logits, (actual[spec.features:] - logits).abs().max().item())
        if list(row[-len(spec.sizes):]) != choices:
            raise AssertionError("Python and Java decoded different actions")
    if worst_features > 2e-6 or worst_logits > 3e-5:
        raise AssertionError((worst_features, worst_logits))
    print(f"V2 policy parity at {cps} CPS: {len(expected)} decisions, feature max {worst_features:.3g}, logit max {worst_logits:.3g}")


if __name__ == "__main__":
    import sys
    for cps in (4, 6, 8, 10, 12, 15, 20, 30):
        check_parity(Path(sys.argv[1]), cps=cps)
