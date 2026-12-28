"""Detached, bounded PPO from frozen v3 with fresh engagement and retention tests."""

import argparse
from collections import Counter, defaultdict
import fcntl
import json
import os
from pathlib import Path
from random import Random
import signal
from statistics import mean
import subprocess
from time import monotonic, perf_counter

from learning.engagement_benchmark import DISTANCES, HASHES, MOTION, RETENTION, YAW, Trial, aggregate, frozen_weights
from learning.feedforward_train import Budget, Stopped, event, launch_worker, show_progress, show_status, write_json

DEFAULT = Path("out/engagement-training-v1")
WEIGHTS = Path("out/engagement-baselines")
BUDGET, INTERVAL, WALL_LIMIT = 1200, 180, 1620
ROLLOUT, LR = 5600, 1e-4
SEED, TRAIN_BASE = 381, 1 << 60
DEV, FINAL = 144_100_000, 145_100_000
TOLERANCE = .0625
OPENERS = ("Grounded", "OpeningCrit")


def scenarios(rng, count, *, close_rehearsal=.5):
    for _ in range(count):
        seed = TRAIN_BASE + rng.randrange(1 << 50)
        band = rng.choices(tuple(DISTANCES), (30, 50, 20))[0]
        rehearsal = band == "close" and rng.random() < close_rehearsal
        if rehearsal:
            yield seed, rng.randrange(2), rng.choice(RETENTION[:2]), band, DISTANCES[band][0], 40, "still", 75
        else:
            yield (seed, rng.randrange(2), rng.choice((*OPENERS, "CatchableRetreat")), band,
                   DISTANCES[band][0], rng.choice(YAW), rng.choice(tuple(MOTION)),
                   rng.choices((75, 150), (80, 20))[0])


def evaluations(final, smoke=False):
    base = FINAL if final else DEV
    styles = (*OPENERS, "Retreat", "HeldoutRetreat") if final else (*OPENERS, "CatchableRetreat")
    for band_index, (band, (distance, _)) in enumerate(DISTANCES.items()):
        pairs = ((8, 24, 8) if final else (4, 8, 4))[band_index]
        for i in range(1 if smoke else pairs):
            motion = tuple(MOTION)[i % len(MOTION)]
            yaw = YAW[(i // len(MOTION) + i % len(MOTION)) % len(YAW)]
            cap = 150 if i % 5 == 4 else 75
            for side in (0, 1):
                for style in styles:
                    yield base + 1000 * band_index + i, side, style, band, distance, yaw, motion, cap
    for i in range(1 if smoke else 24 if final else 12):
        for side in (0, 1):
            for style in (RETENTION if final else RETENTION[:2]):
                yield base + 5000 + i, side, style, "retention", DISTANCES["close"][0], 40, "still", 75


def rate(a, b):
    return a / b if b else 0.


def comparison_rows(rows):
    cells = {}
    for style, band in sorted({(r["style"], r["band"]) for r in rows}):
        cell = [r for r in rows if (r["style"], r["band"]) == (style, band)]
        a = aggregate(cell)
        a.update(wins_rate=rate(a["wins"], a["n"]), timeouts_rate=rate(a["timeouts"], a["n"]),
                 out_rate=rate(a.get("out_of_range", 0), a["taps"]),
                 attack_per_tap=rate(a["attacks"], a["taps"]),
                 closure_rate=rate(a.get("closed_windows", 0), a.get("flee_windows", 0)),
                 aim_mean=mean(r["metrics"].get("first_aim", 360) for r in cell),
                 opening_dealt=mean(sum(h["damage"] for h in r["opening_hits"] if h["learner"]) for r in cell),
                 opening_received=mean(sum(h["damage"] for h in r["opening_hits"] if not h["learner"]) for r in cell))
        cells[f"{style}/{band}"] = a
    return cells


def retention(candidate, baseline):
    results = {}
    for mode, cells in candidate.items():
        for key, c in cells.items():
            if not key.endswith("/retention"):
                continue
            b = baseline[mode][key]
            results[f"{mode}/{key}"] = (c["wins_rate"] + TOLERANCE + 1e-9 >= b["wins_rate"] and
                                        c["timeouts_rate"] <= b["timeouts_rate"] + TOLERANCE + 1e-9)
    return results


def quality(report):
    cells = [report["sampled"][f"{style}/approach"] for style in (*OPENERS, "CatchableRetreat")]
    win_margin = mean(c["wins_rate"] - .5 * c["timeouts_rate"] + (c["dealt"] - c["received"]) / 80 for c in cells)
    return win_margin + .35 * cells[-1]["closure_rate"] - .35 * mean(c["out_rate"] for c in cells) - .004 * mean(
        c["aim_mean"] for c in cells)


def final_report(root, candidate, v3, v4, updates, selected, training_seconds, dev_retained):
    retained = retention(candidate, v3)
    band = [f"{style}/approach" for style in OPENERS]
    catch = "HeldoutRetreat/approach"
    sample, original = candidate["sampled"], v3["sampled"]
    # Require gains on the two targeted weaknesses and preserve opening performance.
    criteria = dict(
        closure=sample[catch]["closure_rate"] >= original[catch]["closure_rate"] + .05,
        selectivity=mean(sample[k]["out_rate"] for k in band) <= mean(original[k]["out_rate"] for k in band) - .05,
        aim=mean(sample[k]["aim_mean"] for k in band) <= mean(original[k]["aim_mean"] for k in band) + 2,
        opener_wins=all(sample[k]["wins_rate"] >= original[k]["wins_rate"] - TOLERANCE for k in band),
        opening_damage=mean(sample[k]["opening_dealt"] - sample[k]["opening_received"] for k in band) >=
        mean(original[k]["opening_dealt"] - original[k]["opening_received"] for k in band) - .2,
    )
    passed = all(criteria.values()) and all(retained.values()) and selected > 0 and dev_retained
    record = dict(updates=updates, selected_update=selected, training_seconds=training_seconds,
                  improved_without_retention_loss=passed, development_retention=dev_retained, engagement=criteria, retention=retained,
                  candidate=candidate, v3=v3, v4=v4)
    write_json(root / "result.json", record)
    with (root / "REPORT.md").open("w") as out:
        print("# Engagement PPO results\n", file=out)
        print(f"Selected update {selected} of {updates}. Active training {training_seconds:.1f} seconds. "
              f"Combined engagement and retention gate **{'passed' if passed else 'did not pass'}**.\n", file=out)
        if not dev_retained:
            print("No trained candidate passed development selection. The strongest trained development snapshot is shown for diagnosis.\n", file=out)
        print("| Mode | Policy | Grounded wins | Critical wins | Catchable retreat wins | Sustained closure | "
              "Opener taps out of range | Opener aim decisions | Opening HP damage margin | Max / Fixed / Counterstep wins |", file=out)
        print("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|", file=out)
        for mode in ("greedy", "sampled"):
            for label, model in (("Frozen v3", v3), ("Frozen v4", v4), ("Selected", candidate)):
                rows = model[mode]
                g, c = (rows[k] for k in band)
                r = rows[catch]
                wins = " / ".join(f"{rows[f'{s}/retention']['wins']}/{rows[f'{s}/retention']['n']}" for s in RETENTION)
                print(f"| {mode} | {label} | {g['wins']}/{g['n']} | {c['wins']}/{c['n']} | "
                      f"{r['wins']}/{r['n']} | {r['closure_rate']:.1%} | {mean(x['out_rate'] for x in (g,c)):.1%} | "
                      f"{mean(x['aim_mean'] for x in (g,c)):.1f} | "
                      f"{mean(x['opening_dealt']-x['opening_received'] for x in (g,c)):+.2f} | {wins} |", file=out)
        print("\nEngagement criteria: " + ", ".join(f"{k} {'pass' if v else 'fail'}" for k, v in criteria.items()), file=out)
        print("\nRetention: " + ", ".join(f"{k} {'pass' if v else 'fail'}" for k, v in retained.items()), file=out)


def train(root, smoke):
    import torch
    from learning.action_study import FeedForward, StudyCollector
    from learning.curriculum import ENTROPY, GAE, GAMMA, optimize, summary
    from learning.curriculum_env import HEADS

    started = monotonic()
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    torch.manual_seed(SEED)
    rng = Random(SEED)
    sampler = torch.Generator().manual_seed(SEED + 1)
    paths = {version: frozen_weights(version, WEIGHTS) for version in HASHES}
    frozen = {version: torch.load(path, weights_only=True, map_location="cpu") for version, path in paths.items()}
    temps = frozen["v3"]["temperatures"]
    model = FeedForward(HEADS, temperatures=temps)
    model.load_state_dict(frozen["v3"]["policy"])
    optimizer = torch.optim.Adam(model.parameters(), lr=LR, eps=1e-5)
    active, updates, ticks = 0., 0, 0
    training_started = None
    seconds = 1 if smoke else BUDGET

    def check():
        if (root / "stop.request").exists():
            raise Stopped
        now = monotonic()
        if now - started >= WALL_LIMIT or (
                training_started is not None and active + now - training_started >= seconds and not smoke):
            raise Budget

    def phase(name):
        write_json(root / "status.json", dict(state="running", phase=name, pid=os.getpid()))

    class TrainingCollector(StudyCollector):
        @staticmethod
        def make_match(job):
            return Trial(job, measured=False)

    class EvalCollector(StudyCollector):
        make_match = staticmethod(Trial)

        def execute(self, match, obs, picked):
            choices = super().execute(match, obs, picked)
            match.sample(obs, choices)
            return choices

    def evaluate(label, policy, *, final):
        report = {}
        for mode in ("greedy", "sampled"):
            collector = EvalCollector(policy, torch.Generator().manual_seed((FINAL if final else DEV) + 71),
                                     check, False, sampled=mode == "sampled")
            rows = [m.result() for m in collector.collect(evaluations(final, smoke))]
            path = root / f"{label}-{mode}.jsonl"
            with path.open("x") as stream:
                for row in sorted(rows, key=lambda r: (r["seed"], r["style"], r["side"])):
                    stream.write(json.dumps(row) + "\n")
            report[mode] = comparison_rows(rows)
        write_json(root / f"{label}-summary.json", report)
        event(root, "evaluation_complete", label=label, final=final, update=updates)
        return report

    def save(path):
        tmp = path.with_suffix(".tmp")
        torch.save(dict(policy=model.state_dict(), optimizer=optimizer.state_dict(), temperatures=temps,
                        active_seconds=active, seed=SEED, config="engagement", ticks=ticks, updates=updates,
                        scenario_rng=rng.getstate(), sampler=sampler.get_state(), torch_rng=torch.get_rng_state()), tmp)
        tmp.replace(path)

    write_json(root / "manifest.json", dict(
        commit=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        torch=str(torch.__version__), baseline_hashes=HASHES, training_budget=seconds, wall_limit=WALL_LIMIT,
        training_seed=SEED, training_base=TRAIN_BASE, dev_base=DEV, final_base=FINAL,
        distance_weights=(30, 50, 20), rehearsal_given_close=.5, rtt_caps=(75, 150), rtt_weights=(80, 20),
        temperatures=temps, lr=LR, gamma=GAMMA, gae=GAE, entropy=ENTROPY,
        checkpoint_seconds=INTERVAL, retention_tolerance=TOLERANCE, smoke=smoke))
    phase("development_baseline")
    initial = evaluate("dev-initial", model, final=False)
    selected, best, next_eval = 0, quality(initial), INTERVAL
    chosen = root / "selected.pt"
    diagnostic = root / "best-trained.pt"
    best_trained, diagnostic_update = -float("inf"), 0
    save(chosen)

    def consider(dev):
        nonlocal best, selected, best_trained, diagnostic_update
        gates, q = retention(dev, initial), quality(dev)
        if q > best_trained:
            best_trained, diagnostic_update = q, updates
            save(diagnostic)
        if q > best and all(gates.values()):
            best, selected = q, updates
            save(chosen)
        event(root, "selection", score=q, retention=gates, selected=selected)

    phase("training")
    while active < seconds:
        training_started = monotonic()
        start = perf_counter()
        collector = TrainingCollector(model, sampler, check, False, training=True, sampled=True)
        episodes, steps = [], 0
        try:
            while steps < (600 if smoke else ROLLOUT):
                bouts = collector.collect(scenarios(rng, 6))
                episodes.extend(bouts)
                steps += sum(m.ticks for m in bouts)
            check()
        except Budget:
            training_started = None
            break
        audit = defaultdict(list)
        optimize(model, optimizer, [m.trajectory for m in episodes],
                 audit=audit, gamma=GAMMA, gae_lambda=GAE, entropy_weight=ENTROPY)
        active += monotonic() - training_started
        training_started = None
        ticks += steps
        updates += 1
        save(root / "latest.pt")
        event(root, "update", phase="training", ticks=ticks, update=updates, active_seconds=active,
              ticks_per_second=round(steps / (perf_counter() - start)),
              distances=Counter(m.spec["band"] for m in episodes), styles=Counter(m.spec["style"] for m in episodes),
              ppo={k: mean(v) for k, v in audit.items()}, **summary(episodes))
        if active >= next_eval or smoke:
            path = root / f"checkpoint-{updates:06}.pt"
            save(path)
            dev = evaluate(f"dev-{updates:06}", model, final=False)
            consider(dev)
            next_eval += INTERVAL
        if smoke:
            break
    # Evaluate the last completed update on development data before locking selection.
    if updates and not smoke and not (root / f"dev-{updates:06}-summary.json").exists():
        save(root / f"checkpoint-{updates:06}.pt")
        dev = evaluate(f"dev-{updates:06}", model, final=False)
        consider(dev)
    phase("heldout")
    dev_retained = selected > 0
    if not dev_retained and diagnostic_update:
        chosen, selected = diagnostic, diagnostic_update
    model.load_state_dict(torch.load(chosen, weights_only=True)["policy"])
    candidate = evaluate("final-selected", model, final=True)
    baselines = {}
    for version, checkpoint in frozen.items():
        reference = FeedForward(HEADS, temperatures=checkpoint["temperatures"])
        reference.load_state_dict(checkpoint["policy"])
        baselines[version] = evaluate(f"final-{version}", reference, final=True)
    final_report(root, candidate, baselines["v3"], baselines["v4"], updates, selected, active, dev_retained)


def worker(root, smoke, fd):
    os.fstat(fd)

    def stop(*_):
        (root / "stop.request").touch()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        train(root, smoke)
    except Stopped:
        state, reason = "stopped", "requested"
    except Budget:
        state, reason = "finished", "wall_clock_limit"
    except Exception as error:
        state, reason = "failed", str(error)
        raise
    else:
        state, reason = "finished", "smoke_complete" if smoke else "evaluation_complete"
    finally:
        event(root, "complete", state=state, reason=reason)
        write_json(root / "status.json", dict(state=state, reason=reason))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("start", "status", "progress", "wait", "stop", "_worker"))
    parser.add_argument("--output", type=Path, default=DEFAULT)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--lock-fd", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()
    root = args.output.resolve()
    if root == Path("out").resolve() or not root.is_relative_to(Path("out").resolve()):
        parser.error("use a run directory under out/")
    if args.command == "start":
        launch_worker(root, "learning.engagement_train", ["--smoke"] if args.smoke else [])
    elif args.command == "_worker":
        worker(root, args.smoke, args.lock_fd)
    elif args.command == "progress":
        show_progress(root)
    elif args.command == "wait" and (root / "run.lock").exists():
        with (root / "run.lock").open() as lock:
            fcntl.flock(lock, fcntl.LOCK_SH)
        show_status(root)
        if (root / "REPORT.md").exists():
            print((root / "REPORT.md").read_text())
    else:
        show_status(root, stop=args.command == "stop")


if __name__ == "__main__":
    main()
