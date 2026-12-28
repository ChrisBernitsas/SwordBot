"""Bounded sampled PPO comparison on calibrated pursuit episodes."""

import argparse
from collections import Counter
import json
from pathlib import Path
from random import Random
from statistics import mean, median
import subprocess
from time import monotonic

from learning.engagement_benchmark import DISTANCES, HASHES, RETENTION, Trial, frozen_weights
from learning.engagement_train import comparison_rows, retention
from learning.feedforward_train import write_json
from learning.pursuit_imitation import human_examples
from learning.pursuit_task import BASES, HORIZON, STYLES, PursuitMatch, direct, jobs

SEEDS = (113, 407)
POINTS = (25_000, 50_000)
ARMS = ("curriculum", "imitation")
BROAD_BASE = 153_000_000
TRAIN = 1 << 61
LIMIT = 460


def retention_jobs(base, pairs, *, final=False):
    for i in range(pairs):
        for seat in (0, 1):
            for style in (RETENTION if final else RETENTION[:2]):
                yield (base + i, seat, style, "retention", DISTANCES["close"][0], 40, "still", 75)


def broad_jobs():
    for band_index, (band, (distance, _)) in enumerate(DISTANCES.items()):
        for i in range(8 if band == "approach" else 4):
            for seat in (0, 1):
                for style in ("Grounded", "OpeningCrit", "Retreat", "HeldoutRetreat"):
                    yield (BROAD_BASE + 1000 * band_index + i, seat, style, band, distance,
                           (15, 60, 110)[i % 3], ("still", "both_in", "offset_exit", "learner_in")[i % 4], 75)


def train_jobs(rng, offset, count=6):
    # Fixed 27% over a 100-episode cycle with a deterministic permutation.
    for j in range(offset, offset + count):
        seed, seat = TRAIN + rng.randrange(1 << 50), rng.randrange(2)
        if (j * 37) % 100 < 27:
            yield seed, seat, rng.choice(RETENTION[:2]), "close", DISTANCES["close"][0], 40, "still", 75
        else:
            yield seed, seat, rng.choice(STYLES), rng.choice((45, 75)), rng.choice((75, 75, 75, 150))


def switch_match(job, training):
    return PursuitMatch(job, short=training) if len(job) == 5 else Trial(job, measured=not training)


def pursuit_summary(rows):
    times = [r["reach_tick"] for r in rows if r["reach_tick"] is not None]
    aims = [r["aim_decisions"] for r in rows if r["aim_decisions"] is not None]
    damage = [r["damage_tick"] for r in rows if r["damage_tick"] is not None]
    return dict(n=len(rows), reach=len(times),
                server_reach=sum(r["server_reach_tick"] is not None for r in rows), reach_median=median(times) if times else None,
                capped_reach=mean(r["reach_tick"] or HORIZON for r in rows),
                aim=len(aims), aim_median=median(aims) if aims else None,
                damage=len(damage), damage_median=median(damage) if damage else None,
                dealt=mean(r["dealt"] for r in rows),
                out_rate=sum(r["out_taps"] for r in rows) / (sum(r["taps"] for r in rows) or 1))


def save_rows(path, rows):
    with path.open("x") as out:
        out.writelines(json.dumps(r) + "\n" for r in rows)


def run(root):
    import torch
    from learning.action_study import FeedForward, StudyCollector
    from learning.curriculum import ENTROPY, GAE, GAMMA, optimize
    from learning.curriculum_env import HEADS

    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    started = monotonic()
    root.mkdir()

    def check():
        if monotonic() - started > LIMIT:
            raise TimeoutError("pursuit comparison time limit")

    def folder(name):
        dest = root / name
        dest.mkdir()
        return dest

    class Collector(StudyCollector):
        def make_match(self, job):
            return switch_match(job, self.training)

        def execute(self, match, obs, picked):
            choices = super().execute(match, obs, picked)
            if not self.training or isinstance(match, PursuitMatch):
                match.sample(obs, choices)
            return choices

    references = [direct(job) for job in jobs("calibration", 12)]
    save_rows(root / "direct-calibration.jsonl", references)
    calibration = {s: pursuit_summary([r for r in references if r["style"] == s])
                   for s in (*STYLES, "sprint")}
    geometry = [direct(job, attack=False) for job in jobs("calibration", 12)]
    save_rows(root / "direct-no-tap-calibration.jsonl", geometry)
    geometry_summary = {s: pursuit_summary([r for r in geometry if r["style"] == s])
                        for s in (*STYLES, "sprint")}
    write_json(root / "calibration.json", dict(combat=calibration, no_taps=geometry_summary))
    if min(calibration[s]["reach"] / calibration[s]["n"] for s in STYLES) < .75:
        raise ValueError("direct reference failed calibration")
    write_json(root / "manifest.json", dict(
        commit=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        weights=HASHES["v3"], seeds=SEEDS, points=POINTS, base=BASES,
        broad_base=BROAD_BASE, rehearsal=.27, demo_batches=64, human_examples_per_batch=6,
        time_limit=LIMIT, torch=str(torch.__version__)))

    match_data, human_rounds = human_examples()
    synth = [sample for job in jobs("demo", 16) for sample in direct(job, collect=True)]
    adult = match_data["supplement"]
    write_json(root / "demos.json", dict(simulated=len(synth), human={k: len(v) for k, v in match_data.items()},
                                       human_rounds=human_rounds))

    fixed = torch.load(frozen_weights("v3", Path("out/engagement-baselines")), weights_only=True, map_location="cpu")

    def model():
        learner = FeedForward(HEADS, temperatures=fixed["temperatures"])
        learner.load_state_dict(fixed["policy"])
        return learner

    def tensors(rows):
        features, actions, mask = zip(*rows)
        return torch.tensor(features), torch.tensor(actions), torch.tensor(mask)

    def loss(model, data):
        inputs, actions, masks = data
        logits, _, _ = model(inputs, None)
        terms = torch.stack([-head.log_softmax(-1).gather(1, actions[:, i:i+1]).squeeze(1)
                             for i, head in enumerate(logits.split(HEADS, -1))], 1)
        return (terms * masks).sum() / masks.sum()

    def human_check(learner):
        with torch.no_grad():
            return float(loss(learner, tensors(match_data["validation"])))

    def warm(learner, rng):
        optimizer = torch.optim.Adam(learner.parameters(), lr=1e-4)
        for _ in range(64):
            check()
            batch = rng.sample(synth, 90) + rng.sample(adult, 6)
            optimizer.zero_grad()
            loss(learner, tensors(batch)).backward()
            optimizer.step()

    def evaluate(learner, path, final):
        report, rest = {}, {}
        base = BASES["final" if final else "dev"]
        pursuit_jobs = list(jobs("final" if final else "dev", 12 if final else 6))
        controls = list(retention_jobs(base + 5000, 16 if final else 8, final=final))
        if final:
            controls.extend(broad_jobs())
        for mode in ("greedy", "sampled"):
            collector = Collector(learner, torch.Generator().manual_seed(base + 71), check,
                                  False, sampled=mode == "sampled")
            task = [m.result() for m in collector.collect(pursuit_jobs)]
            duel = [m.result() for m in collector.collect(controls)]
            save_rows(path / f"pursuit-{mode}.jsonl", task)
            save_rows(path / f"duels-{mode}.jsonl", duel)
            report[mode], rest[mode] = pursuit_summary(task), comparison_rows(duel)
        write_json(path / "evaluation.json", dict(pursuit=report, duels=rest))
        return report, rest

    baseline = model()
    _, base_r = evaluate(baseline, folder("v3-dev"), False)
    print("Calibration passed and frozen V3 scored on development seeds", flush=True)
    selections = []
    for arm in ARMS:
        for seed in SEEDS:
            check()
            torch.manual_seed(seed)
            learner = model()
            rng = Random(seed)
            sampler = torch.Generator().manual_seed(seed + 1)
            prefix = f"{arm}-{seed}"
            if arm == "imitation":
                warm(learner, Random(seed + 2))
                path = folder(prefix + "-warm")
                torch.save(dict(policy=learner.state_dict(), temperatures=fixed["temperatures"]), path / "checkpoint.pt")
                evaluate(learner, path, False)
            optimizer = torch.optim.Adam(learner.parameters(), lr=1e-4, eps=1e-5)
            ticks, bouts = 0, 0
            mix = Counter()
            points = []
            for target in POINTS:
                while ticks < target:
                    collector = Collector(learner, sampler, check, False, training=True, sampled=True)
                    collected, steps = [], 0
                    while steps < min(target - ticks, 3400):
                        matches = collector.collect(train_jobs(rng, bouts))
                        collected.extend(matches)
                        steps += sum(m.ticks for m in matches)
                        bouts += len(matches)
                        mix.update("rehearsal" if isinstance(m, Trial) else m.style for m in matches)
                    optimize(learner, optimizer, [m.trajectory for m in collected],
                             gamma=GAMMA, gae_lambda=GAE, entropy_weight=ENTROPY)
                    ticks += steps
                path = folder(f"{prefix}-{target}")
                torch.save(dict(policy=learner.state_dict(), optimizer=optimizer.state_dict(),
                                temperatures=fixed["temperatures"], ticks=ticks, seed=seed,
                                sampler=sampler.get_state(), rng=rng.getstate(),
                                torch_rng=torch.get_rng_state()), path / "checkpoint.pt")
                outcomes, keeps = evaluate(learner, path, False)
                gates = retention(keeps, base_r)
                score = outcomes["sampled"]
                point = dict(name=path.name, ticks=ticks, mix=dict(mix), retention=gates,
                             score=score["reach"] / score["n"] - .20 * score["capped_reach"] / HORIZON)
                points.append(point)
                write_json(path / "selection.json", point)
            chosen = max(points, key=lambda p: (all(p["retention"].values()), p["score"]))
            selections.append(dict(arm=arm, seed=seed, points=points, chosen=chosen["name"]))
            print(f"{prefix} selected {chosen['name']} on development seeds", flush=True)

    write_json(root / "selections.json", selections)
    # Only after every model selection is locked, open the final suites.
    _, final_v3 = evaluate(baseline, folder("v3-final"), True)
    results = []
    for entry in selections:
        learner = model()
        weights = torch.load(root / entry["chosen"] / "checkpoint.pt", weights_only=True)
        learner.load_state_dict(weights["policy"])
        path = folder(f"{entry['arm']}-{entry['seed']}-final")
        outcomes, rest = evaluate(learner, path, True)
        gates = retention(rest, final_v3)
        record = dict(**entry, pursuit=outcomes, retention=gates, human_loss=human_check(learner))
        results.append(record)
        write_json(root / "results.json", dict(arms=results, v3_human_loss=human_check(baseline)))
        print(f"{path.name} complete", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    root = args.output.resolve()
    if root == Path("out").resolve() or not root.is_relative_to(Path("out").resolve()):
        parser.error("use a fresh directory under out/")
    run(root)
