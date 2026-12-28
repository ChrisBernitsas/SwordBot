"""Detached offline MLP training with a bounded comparison and gated continuation."""

import argparse
from collections import defaultdict, deque
import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
from random import Random
from statistics import mean
import subprocess
import sys
from time import monotonic, perf_counter


DEFAULT = Path("out/feedforward-v1")
SOURCE = Path("out/action-study-v1")
SEEDS = (174, 519)
TEMPERATURES = {"baseline": (1.,) * 7, "sharpened": (1., 1., .55, .55, .70, 1., 1.)}
STYLES = ("Passive", "Limited", "Retaliation", "Easy")
MIX = ("Passive", "Limited", "Retaliation", "Retaliation", "Easy", "Easy", "Easy", "Easy", "Easy", "Easy")
DEV, QUALIFY, FINAL, EXTERNAL = 115_100_000, 115_200_000, 115_300_000, 115_400_000
TRAIN = (1 << 55) + (1 << 52)
SHORT_LIMIT, LONG_LIMIT = 600, 10_800
UPDATE_TICKS, SHORT_TICKS = 5600, 65_000
LONG_INTERVAL, STAGNATION, MIN_DELTA = 180, 7, .025


def write_json(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2) + "\n")
    temporary.replace(path)


def event(root, kind, **values):
    with (root / "progress.jsonl").open("a") as stream:
        stream.write(json.dumps(dict(event=kind, **values), allow_nan=False) + "\n")


def status(root):
    path = root / "status.json"
    return json.loads(path.read_text()) if path.exists() else {"state": "not_started"}


def locked(handle):
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    return False


def launch(root, source, smoke):
    if any(not (source / f"mlp-independent-{seed}" / "selected.pt").is_file() for seed in SEEDS):
        raise SystemExit(f"Missing original MLP checkpoints under {source}")
    options = ["--source", str(source)]
    if smoke:
        options.append("--smoke")
    launch_worker(root, "learning.feedforward_train", options)


def launch_worker(root, module, options):
    root.parent.mkdir(parents=True, exist_ok=True)
    root.mkdir(exist_ok=True)
    with (root / "run.lock").open("a") as lock:
        if locked(lock):
            print(f"Training is already running in {root}")
            return
        if status(root)["state"] != "not_started":
            raise SystemExit("This run directory is already used. Inspect status or select a new --output.")
        write_json(root / "status.json", {"state": "starting"})
        try:
            with (root / "console.log").open("a") as console:
                command = [sys.executable, "-B", "-m", module, "_worker",
                           "--output", str(root), "--lock-fd", str(lock.fileno()), *options]
                process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=console,
                                           stderr=subprocess.STDOUT, pass_fds=(lock.fileno(),),
                                           start_new_session=True)
        except Exception:
            write_json(root / "status.json", {"state": "failed", "reason": "worker launch failed"})
            raise
        print(f"Started detached training PID {process.pid} in {root}")


class Stopped(Exception):
    pass


class Budget(Exception):
    pass


class Run:
    def __init__(self, root, source, smoke):
        import torch
        from learning.action_study import FeedForward, StudyCollector
        from learning.curriculum import jobs_for, optimize, score, summary
        from learning.curriculum_env import GATES, HEADS
        from learning.pilot import LR

        self.root, self.source, self.smoke = root, source, smoke
        self.torch, self.collector = torch, StudyCollector
        self.jobs_for, self.optimize, self.score, self.summary = jobs_for, optimize, score, summary
        self.gates = dict(zip(STYLES, GATES))
        self.model, self.heads, self.lr = FeedForward, HEADS, LR
        self.started = monotonic()
        self.deadline = self.started + SHORT_LIMIT
        torch.set_num_threads(1)
        torch.use_deterministic_algorithms(True)

    def check(self):
        if (self.root / "stop.request").exists():
            raise Stopped
        if monotonic() >= self.deadline:
            raise Budget

    def log(self, kind, **values):
        event(self.root, kind, elapsed_s=round(monotonic() - self.started, 2), **values)

    def phase(self, name):
        write_json(self.root / "status.json", dict(state="running", phase=name, pid=os.getpid()))

    def initialize(self, seed, config):
        torch = self.torch
        torch.manual_seed(seed + 41_021)
        self.seed, self.config = seed, config
        self.policy = self.model(self.heads, temperatures=TEMPERATURES[config])
        source = self.source / f"mlp-independent-{seed}" / "selected.pt"
        weights = torch.load(source, weights_only=True)
        self.policy.load_state_dict(weights["policy"])
        self.optimizer = torch.optim.Adam(self.policy.parameters(), lr=self.lr, eps=1e-5)
        self.sampler = torch.Generator().manual_seed(seed + 41_022)
        self.rng = Random(seed + 41_023)
        self.ticks = self.updates = 0

    def save(self, path):
        temporary = path.with_suffix(".pt.tmp")
        self.torch.save(dict(policy=self.policy.state_dict(), optimizer=self.optimizer.state_dict(),
                             seed=self.seed, config=self.config, temperatures=TEMPERATURES[self.config],
                             sampler=self.sampler.get_state(), rng=self.rng.getstate(),
                             torch_rng=self.torch.get_rng_state(), ticks=self.ticks, updates=self.updates),
                        temporary)
        temporary.replace(path)

    def restore(self, path, *, optimizer=False):
        torch = self.torch
        checkpoint = torch.load(path, weights_only=True)
        self.initialize(checkpoint["seed"], checkpoint["config"])
        self.policy.load_state_dict(checkpoint["policy"])
        self.ticks, self.updates = checkpoint["ticks"], checkpoint["updates"]
        if optimizer:
            self.optimizer.load_state_dict(checkpoint["optimizer"])
            self.sampler.set_state(checkpoint["sampler"])
            self.rng.setstate(checkpoint["rng"])
            torch.set_rng_state(checkpoint["torch_rng"])

    def train_update(self, folder, styles, target):
        from learning.curriculum import ENTROPY, GAE, GAMMA

        start = perf_counter()
        collector = self.collector(self.policy, self.sampler, self.check, False, training=True, sampled=True)
        steps, bouts = 0, []
        while steps < target:
            jobs = [(TRAIN + self.rng.randrange(1 << 50), self.rng.randrange(2),
                     self.rng.choice(styles), 75, dict(half_separation=(1.3, 3), yaw_offset=40))
                    for _ in range(6)]
            cohort = collector.collect(jobs)
            steps += sum(match.ticks for match in cohort)
            bouts.extend(cohort)
        self.check()
        audit = defaultdict(list)
        self.optimize(self.policy, self.optimizer, [match.trajectory for match in bouts],
                      audit=audit, gamma=GAMMA, gae_lambda=GAE, entropy_weight=ENTROPY)
        self.ticks += steps
        self.updates += 1
        self.save(folder / "latest.pt")
        self.log("update", phase=folder.name, seed=self.seed, config=self.config, ticks=self.ticks,
                 update=self.updates, ticks_per_second=round(steps / (perf_counter() - start)),
                 ppo={key: mean(values) for key, values in audit.items()}, **self.summary(bouts))

    def evaluate(self, folder, label, base, pairs, *, styles=STYLES):
        all_rows, gates, quality = {}, {}, {}
        for style in styles:
            i = (*STYLES, "Counterstep").index(style)
            reports = []
            start = base + i * 1000
            for sampled, mode in ((False, "greedy"), (True, "sampled")):
                collector = self.collector(self.policy, self.torch.Generator().manual_seed(start + 357),
                                           self.check, False, sampled=sampled)
                matches = collector.collect(self.jobs_for(style, start, 1 if self.smoke else pairs[style]))
                report = self.summary(matches)
                reports.append(report)
                all_rows[f"{style}/{mode}"] = [match.result() for match in matches]
                self.log("evaluation", phase=folder.name, label=label, config=self.config, seed=self.seed,
                         ticks=self.ticks, style=style, mode=mode, behavior=collector.behavior, **report)
            if style in self.gates:
                gates[style], quality[style] = self.score(reports, self.gates[style])
        write_json(folder / f"{label}.json", all_rows)
        if not gates:
            return
        metric = mean(quality[style] for style in ("Limited", "Retaliation", "Easy"))
        self.log("gates", phase=folder.name, label=label, config=self.config, seed=self.seed,
                 ticks=self.ticks, gates=gates, quality=metric)
        return all(gates.values()), metric

    def compare(self):
        pairs = dict.fromkeys(STYLES, 24)
        candidates, external = [], []
        for seed in SEEDS:
            for config in TEMPERATURES:
                folder = self.root / f"{config}-{seed}"
                folder.mkdir()
                self.initialize(seed, config)
                initial = folder / "initial.pt"
                self.save(initial)
                passed, quality = self.evaluate(folder, "initial", DEV, pairs)
                best = quality, initial
                if passed:
                    candidates.append((quality, initial))
                for stage, styles in enumerate((MIX[:4], MIX)):
                    target = self.ticks + (300 if self.smoke else SHORT_TICKS)
                    while self.ticks < target:
                        self.train_update(folder, styles, min(UPDATE_TICKS, target - self.ticks))
                    path = folder / f"stage-{stage + 1}.pt"
                    self.save(path)
                    passed, quality = self.evaluate(folder, f"stage-{stage + 1}", DEV, pairs)
                    if quality > best[0]:
                        best = quality, path
                    if passed:
                        candidates.append((quality, path))
                external.append(best[1])
        if not self.smoke:
            for path in external:
                self.restore(path)
                self.evaluate(path.parent, "external", EXTERNAL, {"Counterstep": 16}, styles=("Counterstep",))
        # One new confirmation suite for the dev-selected candidate. Counterstep
        # remains an external report and has no effect on eligibility or ranking.
        if self.smoke or not candidates:
            return "smoke_complete" if self.smoke else "development_gate_failed"
        path = max(candidates, key=lambda candidate: candidate[0])[1]
        self.phase("qualification")
        self.restore(path, optimizer=True)
        confirmation = dict.fromkeys((*STYLES, "Counterstep"), 16)
        confirmation.update(Retaliation=24, Easy=48)
        passed, _ = self.evaluate(self.root, "qualification", QUALIFY, confirmation, styles=(*STYLES, "Counterstep"))
        if not passed:
            return "qualification_gate_failed"
        return self.continue_training(path, confirmation)

    def continue_training(self, path, confirmation):
        folder = self.root / "continuation"
        folder.mkdir()
        self.phase("continuation")
        self.deadline = monotonic() + LONG_LIMIT
        self.restore(path, optimizer=True)
        # New seed stream for continuation; preserve optimizer and sampler state.
        self.rng.seed(self.seed + 61_023)
        best = folder / "best.pt"
        self.save(best)
        self.save(folder / "latest.pt")
        self.log("continuation", source=str(path.relative_to(self.root)), seed=self.seed,
                 config=self.config, max_seconds=LONG_LIMIT, starting_ticks=self.ticks)
        pairs = dict.fromkeys(STYLES, 24)
        _, best_quality = self.evaluate(folder, "starting", DEV, pairs)
        watermark, stale = best_quality, 0
        next_eval = monotonic() + LONG_INTERVAL
        stop_reason = "continuation_budget"
        try:
            while monotonic() < self.deadline - 90:
                self.train_update(folder, MIX, UPDATE_TICKS)
                if monotonic() >= next_eval:
                    label = f"checkpoint-{self.updates:06}"
                    self.save(folder / f"{label}.pt")
                    passed, quality = self.evaluate(folder, label, DEV, pairs)
                    if passed and quality > best_quality:
                        best_quality = quality
                        self.save(best)
                    if passed and quality >= watermark + MIN_DELTA:
                        watermark, stale = quality, 0
                    else:
                        stale += 1
                    self.log("stagnation", checks=stale, best_quality=best_quality, ticks=self.ticks)
                    if stale >= STAGNATION:
                        stop_reason = "stagnation"
                        break
                    next_eval += LONG_INTERVAL
        except Budget:
            return stop_reason
        self.restore(best)
        passed, _ = self.evaluate(folder, "final", FINAL, confirmation, styles=(*STYLES, "Counterstep"))
        self.log("final_result", selected_ticks=self.ticks, gates_passed=passed)
        return stop_reason


def work(root, source, smoke, lock_fd):
    # The lock descriptor was inherited from the launcher and lives with the worker.
    os.fstat(lock_fd)
    def stop(*_):
        (root / "stop.request").touch()
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        run = Run(root, source, smoke)
        run.phase("comparison")
        inputs = {str(seed): hashlib.sha256(
            (source / f"mlp-independent-{seed}" / "selected.pt").read_bytes()).hexdigest() for seed in SEEDS}
        write_json(root / "manifest.json", dict(
            commit=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
            python=sys.version, torch=run.torch.__version__, inputs=inputs, source=str(source),
            seeds=SEEDS, temperatures=TEMPERATURES, training_seed_base=TRAIN, development_base=DEV,
            qualification_base=QUALIFY, final_base=FINAL, external_base=EXTERNAL, gates=run.gates, mix=MIX, smoke=smoke,
            short_limit=SHORT_LIMIT, long_limit=LONG_LIMIT, short_ticks=SHORT_TICKS,
            eval_interval=LONG_INTERVAL, stagnation=STAGNATION, min_delta=MIN_DELTA))
        reason = run.compare()
    except Stopped:
        state, reason = "stopped", "requested"
    except Budget:
        state, reason = "finished", "wall_clock_limit"
    except Exception as error:
        state, reason = "failed", str(error)
        raise
    else:
        state = "finished"
    finally:
        if "state" in locals():
            event(root, "complete", state=state, reason=reason)
            write_json(root / "status.json", dict(state=state, reason=reason))


def show_progress(root):
    path = root / "progress.jsonl"
    if not path.exists():
        print("No progress recorded yet.")
        return
    recent = deque(maxlen=16)
    latest_update = None
    with path.open() as stream:
        for line in stream:
            if not line.endswith("\n"):
                break
            row = json.loads(line)
            if row["event"] == "update":
                latest_update = row
            else:
                recent.append(row)
    if latest_update:
        row = latest_update
        print(f"Latest update  {row['phase']}  {row['ticks']:,} ticks  "
              f"{row['ticks_per_second']:,} ticks/s  {row['wins']}/{row['matches']} training wins")
    for row in recent:
        if row["event"] == "evaluation":
            print(f"{row['phase']} {row['label']} {row['style']} {row['mode']}  "
                  f"{row['wins']}/{row['matches']} wins  {row['timeouts']} timeouts  "
                  f"{row['dealt']:.1f}/{row['received']:.1f} HP dealt/received")
        else:
            print(json.dumps(row))

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("start", "status", "progress", "stop", "_worker"))
    parser.add_argument("--output", type=Path, default=DEFAULT)
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--lock-fd", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()
    root, source = args.output.resolve(), args.source.resolve()
    if not root.is_relative_to(Path("out").resolve()) or root == Path("out").resolve():
        parser.error("choose a run directory under out/")
    if args.command == "start":
        launch(root, source, args.smoke)
    elif args.command == "_worker":
        work(root, source, args.smoke, args.lock_fd)
    elif args.command == "progress":
        show_progress(root)
    else:
        show_status(root, stop=args.command == "stop")


def show_status(root, *, stop=False):
    if not (root / "run.lock").exists():
        print(json.dumps(status(root)))
    else:
        with (root / "run.lock").open("r") as lock:
            active = locked(lock)
            result = dict(status(root), running=active)
            if stop and active and result["state"] in ("starting", "running"):
                (root / "stop.request").touch()
                result["stop_requested"] = True
            if not active and result["state"] in ("starting", "running"):
                result["state"] = "interrupted"
            print(json.dumps(result))


if __name__ == "__main__":
    main()
