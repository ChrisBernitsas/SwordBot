"""Matched two-seed micro-probe of rehearsal frequency and early checkpoints."""

import argparse
from collections import Counter
import json
from pathlib import Path
from random import Random
import subprocess
from time import monotonic

from learning.engagement_benchmark import DISTANCES, HASHES, RETENTION, Trial, frozen_weights
from learning.engagement_train import LR, OPENERS, comparison_rows, quality, retention, scenarios
from learning.feedforward_train import write_json

SEEDS = (271, 823)
ARMS = {"rehearsal15": .5, "rehearsal27": .9}
MILESTONES = (50_000, 100_000)
DEV, HOLDOUT, LIMIT = 146_000_000, 147_000_000, 420


def evaluation_jobs(final):
    base = HOLDOUT if final else DEV
    for i in range(16 if final else 8):
        for side in (0, 1):
            for style in (*OPENERS, "HeldoutRetreat" if final else "CatchableRetreat"):
                yield (base + i, side, style, "approach", DISTANCES["approach"][0],
                       (15, 60, 110)[i % 3], ("still", "both_in", "offset_exit", "learner_in")[i % 4], 75)
    for i in range(24 if final else 16):
        for side in (0, 1):
            for style in (RETENTION if final else RETENTION[:2]):
                yield base + 1000 + i, side, style, "retention", DISTANCES["close"][0], 40, "still", 75


def run(root):
    import torch
    from learning.action_study import FeedForward, StudyCollector
    from learning.curriculum import ENTROPY, GAE, GAMMA, optimize
    from learning.curriculum_env import HEADS

    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    root.mkdir()
    started = monotonic()

    def budget():
        if monotonic() - started >= LIMIT:
            raise TimeoutError("Micro-probe wall-clock cap reached")

    weights = frozen_weights("v3", Path("out/engagement-baselines"))
    checkpoint = torch.load(weights, weights_only=True, map_location="cpu")
    write_json(root / "manifest.json", dict(
        commit=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        v3=HASHES["v3"], seeds=SEEDS, dev=DEV, holdout=HOLDOUT, milestones=MILESTONES,
        close_rehearsal=ARMS, max_wall_seconds=LIMIT))

    def fresh():
        model = FeedForward(HEADS, temperatures=checkpoint["temperatures"])
        model.load_state_dict(checkpoint["policy"])
        return model

    class ProbeCollector(StudyCollector):
        make_match = staticmethod(Trial)

        def execute(self, match, obs, picked):
            action = super().execute(match, obs, picked)
            match.sample(obs, action)
            return action

    class TrainingCollector(StudyCollector):
        @staticmethod
        def make_match(job):
            return Trial(job, measured=False)

    def evaluate(path, model, final):
        reports = {}
        for mode in ("greedy", "sampled"):
            collector = ProbeCollector(model, torch.Generator().manual_seed((HOLDOUT if final else DEV) + 5),
                                       budget, False, sampled=mode == "sampled")
            rows = [trial.result() for trial in collector.collect(evaluation_jobs(final))]
            with (path / f"{mode}.jsonl").open("x") as stream:
                stream.writelines(json.dumps(row) + "\n" for row in rows)
            reports[mode] = comparison_rows(rows)
        write_json(path / "summary.json", reports)
        return reports

    def folder(name):
        path = root / name
        path.mkdir()
        return path

    baseline = evaluate(folder("v3-dev"), fresh(), False)
    holdout = evaluate(folder("v3-holdout"), fresh(), True)
    decisions = []
    for seed in SEEDS:
        for label, frequency in ARMS.items():
            torch.manual_seed(seed)
            model = fresh()
            optimizer = torch.optim.Adam(model.parameters(), lr=LR, eps=1e-5)
            rng = Random(seed)
            sampler = torch.Generator().manual_seed(seed + 1)
            num_ticks, update = 0, 0
            exposure = Counter()
            points = []
            for step, target in enumerate(MILESTONES, 1):
                while num_ticks < target:
                    collector = TrainingCollector(model, sampler, budget, False, training=True, sampled=True)
                    episodes, steps = [], 0
                    while steps < min(ROLL_OUT, target - num_ticks):
                        bouts = collector.collect(scenarios(rng, 6, close_rehearsal=frequency))
                        steps += sum(m.ticks for m in bouts)
                        episodes.extend(bouts)
                    optimize(model, optimizer, [m.trajectory for m in episodes],
                             gamma=GAMMA, gae_lambda=GAE, entropy_weight=ENTROPY)
                    exposure.update(m.spec["style"] for m in episodes)
                    num_ticks += steps
                    update += 1
                path = folder(f"{label}-{seed}-point{step}")
                torch.save(dict(policy=model.state_dict(), temperatures=checkpoint["temperatures"],
                                optimizer=optimizer.state_dict(), ticks=num_ticks, update=update,
                                seed=seed, scenario_rng=rng.getstate(), sampler=sampler.get_state(),
                                torch_rng=torch.get_rng_state()), path / "checkpoint.pt")
                report = evaluate(path, model, False)
                kept = retention(report, baseline)
                point = dict(step=step, ticks=num_ticks, exposure=dict(exposure), score=quality(report),
                             retention=kept, name=path.name)
                points.append(point)
                write_json(path / "selection.json", point)
            selected = max(points, key=lambda p: (all(p["retention"].values()), p["score"]))
            chosen = torch.load(root / selected["name"] / "checkpoint.pt", weights_only=True)
            model.load_state_dict(chosen["policy"])
            final = evaluate(folder(f"{label}-{seed}-holdout"), model, True)
            record = dict(seed=seed, arm=label, points=points, selected=selected["step"],
                          holdout_retention=retention(final, holdout))
            decisions.append(record)
            write_json(root / "decisions.json", decisions)
            print(f"{label} seed {seed}: evaluated point {selected['step']}", flush=True)


ROLL_OUT = 4096

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    root = args.output.resolve()
    if not root.is_relative_to(Path("out").resolve()) or root == Path("out").resolve():
        parser.error("use a fresh directory under out/")
    run(root)
