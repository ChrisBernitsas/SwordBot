"""Small two-lineage continuation tests with real collection and optimizer updates."""

from contextlib import contextmanager, redirect_stdout
from dataclasses import replace
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

try:
    import torch
except ImportError:
    torch = None


@unittest.skipIf(torch is None, "PyTorch is required")
class SustainedResumeTest(unittest.TestCase):
    def setUp(self):
        from learning import sustained_v2 as runner
        from learning.bedwars_rollout import policy_snapshot
        from learning.league_architecture import LeagueActor

        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.runner = runner
        critic = runner.Critic(runner.FEATURES)
        self.critic = self.root / "critic.pt"
        torch.save(critic.state_dict(), self.critic)
        from learning.bedwars_train import SIZES
        temps = (1.,) * len(SIZES)
        archive = LeagueActor(SIZES, temperatures=temps, input_features=runner.FEATURES)
        self.snapshots = {"B-73907": policy_snapshot(archive, temps)}

    def run_segment(self, name, *, source=None, stop_at=None, native=None):
        from learning.nextgen_rollout import Bout
        run = self.runner
        output = self.root / name
        collect, save_bundle, training_job = run.collect, run.save_bundle, run.training_job
        finished_at = []

        def train_job(*args):
            return replace(training_job(*args), tick_limit=8)

        def collect_or_score(pool, state, jobs, **kw):
            if kw.get("training"):
                return collect(pool, state, jobs, **kw)
            # Deterministic small panels make gate transitions and archives
            # reachable while training still runs the actual simulator/PPO.
            return [Bout(dict(win=True, timeouts=False, ticks=4, stats={}, kit=((20, ""), (20, "")),
                              rtt=(0, 0), band=j.band, rival=j.rival), [], []) for j in jobs]

        @contextmanager
        def serial(_workers, *, mp_context, initializer, initargs):
            initializer(*initargs)
            yield None

        def save(*args):
            save_bundle(*args)
            count = sum(lineage.updates for lineage in args[1])
            if stop_at is not None and count >= stop_at and not finished_at:
                finished_at.append(count)
                (output / "STOP").touch()

        args = ["sustained_v2", "--output", str(output)]
        if source:
            args += ["--resume-from", str(source)]
        else:
            args += ["--ticks", "184", "--seconds", "60", "--seeds", "17", "23", "--fights", "2", "--width", "2",
                     "--checkpoint-every", "1", "--gate-every", "1", "--eval-every", "53",
                     "--gate-pairs", "1", "--eval-replicas", "1", "--direct-pairs", "1", "--workers", "1"]
        if native:
            args += ["--rollout-backend", "native", "--native-library", str(native), "--allow-backend-change"]
        with patch.multiple(run, MAX_FIGHT=8, PRETRAINED_CRITIC=self.critic, LEARNED=("B-73907",),
                            references=lambda: self.snapshots, training_job=train_job, collect=collect_or_score,
                            ProcessPoolExecutor=serial, save_bundle=save),              patch.object(run.signal, "signal"), patch("sys.argv", args), redirect_stdout(io.StringIO()):
            run.main()
        if stop_at:
            self.assertEqual(finished_at, [stop_at])
        return output

    def bundle(self, path):
        return torch.load(path / "continuation.pt", map_location="cpu", weights_only=True)

    def assert_nested(self, expected, actual, atol):
        if isinstance(expected, dict):
            self.assertEqual(expected.keys(), actual.keys())
            for key, value in expected.items():
                self.assert_nested(value, actual[key], atol)
        elif isinstance(expected, torch.Tensor):
            torch.testing.assert_close(expected, actual, atol=atol, rtol=0)
        else:
            self.assertEqual(expected, actual)

    def test_interrupted_continuation_python_and_native(self):
        from learning.sustained_resume import complete_evaluations, log_rows, read_resume
        from physics.native_event_wave import build

        uninterrupted = self.run_segment("full")
        source = self.run_segment("stop", stop_at=15)
        with self.assertRaisesRegex(ValueError, "still exists"):
            read_resume(source)
        # Model an exited source process inside this unit test.
        (source / "pid").write_text("2147483000\n")
        committed = {name: (source / name).read_bytes() for name in ("progress.jsonl", "evaluation.jsonl")}
        for name in committed:
            with (source / name).open("ab") as log:
                log.write(b"uncommitted tail")
        source_before = {p.name: p.read_bytes() for p in source.iterdir()}
        expected = self.bundle(uninterrupted)
        saved = self.bundle(source)
        self.assertTrue(saved["archive"], "split must take place after an archive exists")
        resumed = self.run_segment("resumed", source=source)
        native = self.run_segment("native", source=source, native=build(self.root / "wave.so"))
        for folder, tolerance in ((resumed, 0.), (native, 5e-6)):
            actual = self.bundle(folder)
            expected_archive = [(label, name) for label, name, _ in expected["archive"]]
            self.assertEqual(expected_archive, [(label, name) for label, name, _ in actual["archive"]])
            for a, b in zip(expected["lineages"], actual["lineages"], strict=True):
                for key in a:
                    if key not in ("train_seconds", "baseline"):
                        self.assert_nested(a[key], b[key], tolerance)
                self.assertEqual({k: v[0] for k, v in a["baseline"].items()},
                                 {k: v[0] for k, v in b["baseline"].items()})
            self.assert_nested(expected["rng"], actual["rng"], 0.)
            for name in actual["logs"]:
                data = (folder / name).read_bytes()
                self.assertTrue(data.startswith(committed[name]))
                self.assertNotIn(b"uncommitted tail", data)
            progress = "progress.jsonl"
            def rows(path, state):
                return list(log_rows(path / progress, state["logs"][progress]))
            self.assertEqual(complete_evaluations(rows(uninterrupted, expected)),
                             complete_evaluations(rows(folder, actual)))
            def updates(path, state):
                return [(r["lineage"], r["ticks"], r["rollout_fights"], r["rivals"], r["result"])
                        for r in rows(path, state) if r["kind"] == "update"]
            self.assertEqual(updates(uninterrupted, expected), updates(folder, actual))
        self.assertEqual(source_before, {p.name: p.read_bytes() for p in source.iterdir()})
        from learning.sustained_v2 import parser, resolve_options
        loaded = read_resume(source)
        for changed, match in ((["--width", "4"], "--allow-backend-change"),
                               (["--fights", "4"], "--fights"),
                               (["--cps", "24"], "--cps")):
            args = parser().parse_args(["--output", str(self.root / "invalid"), *changed])
            with self.assertRaisesRegex(ValueError, match):
                resolve_options(args, loaded)

    def test_legacy_recovery_uses_gate_log_after_checkpoint(self):
        from learning.sustained_resume import LEGACY_COMMIT, read_resume
        source = self.root / "legacy"
        source.mkdir()
        label = "v2-17"
        cfg = dict(commit=LEGACY_COMMIT, seeds=[17], checkpoint_every=20, gate_every=10, eval_every=35)
        (source / "config.json").write_text(json.dumps(cfg))
        (source / "pid").write_text("2147483000\n")
        (source / "evaluation.jsonl").touch()
        state = dict(seed=17, ticks=42, updates=1, ordinal=2, stage="contact")
        torch.save(state, source / "17.pt")
        (source / "a.pt").write_bytes(b"archive")
        rows = [
            dict(kind="update", lineage=label, ticks=42, rollout_fights=2, rollout_ticks=42, active_seconds=1.5),
            dict(kind="gate", lineage=label, stage="retaliation", consecutive=0, probe=2, ticks=42),
            dict(kind="archived", label="example", weights="a.pt"),
            dict(kind="finished", checkpoints=["17.pt"], ticks_by_lineage={label: 42}, wall_seconds=7.),
        ]
        (source / "progress.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
        resume = read_resume(source)
        self.assertEqual(tuple(resume.archive), ("example",))
        recovered = self.runner.recover_legacy(resume.states[0], resume.rows, set(), cfg)
        self.assertEqual((recovered["stage"], recovered["probe"], recovered["train_seconds"],
                          recovered["next_gate"], recovered["next_save"], recovered["next_eval"]),
                         ("retaliation", 2, 1.5, 52, 60, 35))
