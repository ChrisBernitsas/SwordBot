from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from learning.feedforward_train import DEV, EXTERNAL, QUALIFY, Run, TEMPERATURES


class TrainingGateTest(unittest.TestCase):
    def compare(self, dev_pass=False, qualification_pass=False, smoke=False):
        with TemporaryDirectory() as root:
            run = Run.__new__(Run)
            run.root, run.smoke = Path(root), smoke
            run.initialize = Mock(side_effect=lambda *_: setattr(run, "ticks", 0))
            run.train_update = Mock(side_effect=lambda _, __, target: setattr(run, "ticks", run.ticks + target))
            run.save = Mock()
            run.restore, run.phase = Mock(), Mock()
            run.continue_training = Mock(return_value="stagnation")

            def evaluate(_, label, base, pairs, *, styles=()):
                if base == DEV:
                    return dev_pass and label == "stage-2", 0.1
                if base == EXTERNAL:
                    self.assertEqual(styles, ("Counterstep",))
                    return
                self.assertEqual(base, QUALIFY)
                self.assertIn("Counterstep", styles)
                self.assertEqual(pairs["Easy"], 48)
                return qualification_pass, 0.1

            run.evaluate = Mock(side_effect=evaluate)
            return run.compare(), run

    def test_development_failure_blocks_continuation(self):
        result, run = self.compare()
        self.assertEqual(result, "development_gate_failed")
        self.assertTrue(all(not call.kwargs for call in run.restore.call_args_list))
        run.continue_training.assert_not_called()

    def test_qualification_failure_blocks_continuation(self):
        result, run = self.compare(dev_pass=True)
        self.assertEqual(result, "qualification_gate_failed")
        self.assertTrue(run.restore.call_args.kwargs["optimizer"])
        run.continue_training.assert_not_called()

    def test_gates_send_dev_checkpoint_to_continuation(self):
        result, run = self.compare(dev_pass=True, qualification_pass=True)
        self.assertEqual(result, "stagnation")
        path = run.continue_training.call_args.args[0]
        self.assertEqual(path.name, "stage-2.pt")
        self.assertEqual(run.restore.call_args.args, (path,))
        self.assertTrue(run.restore.call_args.kwargs["optimizer"])

    def test_smoke_cannot_continue(self):
        result, run = self.compare(dev_pass=True, qualification_pass=True, smoke=True)
        self.assertEqual(result, "smoke_complete")
        run.continue_training.assert_not_called()


    def test_continuation_preserves_checkpoints_and_stops_on_stagnation(self):
        with TemporaryDirectory() as root:
            run = Run.__new__(Run)
            run.root = Path(root)
            run.seed, run.config, run.ticks, run.updates = 174, "sharpened", 100, 1
            run.restore, run.phase, run.save, run.log = Mock(), Mock(), Mock(), Mock()
            run.rng = Mock()
            run.evaluate = Mock(return_value=(True, .7))
            now = 0

            def update(*_):
                nonlocal now
                now += 180
                run.ticks += 5600
                run.updates += 1

            run.train_update = update
            chosen = run.root / "selected.pt"
            with patch("learning.feedforward_train.monotonic", side_effect=lambda: now):
                self.assertEqual(run.continue_training(chosen, {}), "stagnation")
            saved = [call.args[0].name for call in run.save.call_args_list]
            self.assertEqual(sum(name.startswith("checkpoint-") for name in saved), 7)
            self.assertEqual(run.evaluate.call_args.args[1], "final")
            self.assertEqual(run.restore.call_args.args[0].name, "best.pt")


class TrainingDistributionTest(unittest.TestCase):
    def test_rollout_and_ppo_use_same_tempered_distribution(self):
        try:
            import torch
        except ModuleNotFoundError:
            self.skipTest("run with the local Torch training environment")
        from learning.action_study import FeedForward, SIZE, StudyCollector
        from learning.curriculum_env import HEADS

        original = FeedForward(HEADS)
        model = FeedForward(HEADS, temperatures=TEMPERATURES["sharpened"])
        model.load_state_dict(original.state_dict(), strict=True)
        inputs = torch.arange(3 * SIZE, dtype=torch.float32).reshape(3, 1, SIZE) / SIZE
        raw, raw_value, _ = original(inputs, None)
        logits, value, _ = model(inputs, None)
        torch.testing.assert_close(value, raw_value)
        for raw_head, head, temperature in zip(raw.split(HEADS, -1), logits.split(HEADS, -1),
                                                TEMPERATURES["sharpened"]):
            torch.testing.assert_close(head, raw_head / temperature)
            torch.testing.assert_close(head.argmax(-1), raw_head.argmax(-1))

        collector = StudyCollector(model, torch.Generator().manual_seed(44), lambda: None,
                                   False, sampled=True)
        heads = [head.detach().squeeze(1) for head in logits.split(HEADS, -1)]
        action, old_logp = collector.choose(heads, None, None, None)
        action = torch.tensor(action)
        new_logp = sum(torch.distributions.Categorical(logits=head).log_prob(action[:, i])
                       for i, head in enumerate(heads))
        torch.testing.assert_close((new_logp - torch.tensor(old_logp)).exp(), torch.ones(3))
