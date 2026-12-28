"""Bounded offline league with evolving historical opponents and fixed development panels."""

import argparse
from collections import Counter
from dataclasses import replace
from itertools import product
import json
from pathlib import Path
from random import Random
from signal import SIGALRM, alarm, signal
from statistics import mean
from time import monotonic

import torch

from learning.action_study import SIZE
from learning.bedwars_league import BOUTS, COHORTS, WORKERS, evaluate, training_plan
from learning.bedwars_league_equipment import PRIOR_B, SEVERITIES, V4, V4_SHA256, equip, verified_snapshot
from learning.bedwars_mixed import (
    ARMOR_CROSS, DEV_SEED_BASE, DISTANCE_BANDS, HISTORICAL, MixedJob, REFERENCE_SHA256, RTT_RANGES, reference_paths,
)
from learning.bedwars_reward_study import Arm, Deadline, assert_return, expired, train_update
from learning.bedwars_rollout import CURRENT, Rollouts, load_snapshot, mixed_reference_snapshots, policy_snapshot
from learning.bedwars_space import OBSERVATION_SIZE
from learning.bedwars_train import FEATURES, LR, SIZES
from learning.curriculum_env import HEADS
from learning.league_archive import archive_checkpoint, historical_weights, matrix_results
from learning.scripted_population import PILOT_STYLES, TRAIN_STYLES

BASE = DEV_SEED_BASE + 120_000
SOURCE = Path("out/bedwars-league-equipment-v1")
INITIAL = "B-73907"
SEED = 85703
SCRIPTED = ("Easy", "Medium", "Hard", "Max", "Fixed", *TRAIN_STYLES)
# These are maximum planned challenges. Other scripted bouts retain independent kit draws.
KIT_CAP = {"Easy": "severe", "Medium": "severe", "Max": "moderate", "Fixed": "mild"}
CHECKPOINT_EVERY = 100
EVALUATE_EVERY = 300
RECENT_LIMIT = 4
MIN_UPDATES = 1500
PATIENCE = 5
MIN_GAIN = .02


def calibrate_job(job):
    cap = KIT_CAP.get(job.rival)
    if job.stratum != "scripted" or cap is None:
        return job
    rng = Random(job.seed ^ 0x4C144CE)
    if rng.randrange(6):
        return job
    return equip(job, rng.choice(SEVERITIES[:SEVERITIES.index(cap) + 1]))


def jobs_for(seed, update, weights):
    plan = training_plan(seed, update, self_play=True, historical=weights, scripted=SCRIPTED)

    def jobs(rng):
        return [calibrate_job(job) for job in plan(rng)]

    return jobs


def development():
    cells = product((*PILOT_STYLES, "Easy", "Medium", "Hard"), DISTANCE_BANDS, ARMOR_CROSS, RTT_RANGES)
    for i, (style, band, armor, rtt) in enumerate(cells):
        for seat in (0, 1):
            yield MixedJob(BASE + i, seat, style, "crossed", band, armor, rtt,
                           (25, 70, 105)[i % 3], record_behavior=True)
    for style, i, seat in product(("Max", "Fixed", "Counterstep"), range(48), (0, 1)):
        yield MixedJob(BASE + 1000 + i, seat, style, "anchor", "close", ("diamond", "diamond"),
                       ((0, 75), (0, 75)), 40, ((20., 20.), (20., 20.)), record_behavior=True)


def sparring(refresh, *, final=False):
    # Disjoint seeds for weighting vs reporting. Both latency directions appear in each layout.
    start = BASE + (40_000 if final else 3_000 + 64 * refresh)
    layouts = product(DISTANCE_BANDS, ARMOR_CROSS, RTT_RANGES[:3])
    for i, (band, armor, latency) in enumerate(layouts):
        if not final and i % 3 != (i // 3 + refresh) % 3:
            continue
        for seat in (0, 1):
            yield MixedJob(start + i, seat, CURRENT, "direct" if final else "matchmaking", band,
                           armor, latency, (25, 70, 105)[i % 3], record_behavior=True)


def checkpoint_catalog():
    v3, approach = reference_paths()
    references = {
        "FrozenV3": (v3, REFERENCE_SHA256["FrozenV3"], HEADS, SIZE, 0),
        "FrozenV4": (V4, V4_SHA256, HEADS, SIZE, 0),
        "FrozenApproach": (approach, REFERENCE_SHA256["FrozenApproach"], SIZES, FEATURES, 8254),
        **{label: (path, digest, SIZES, FEATURES, 350) for label, (path, digest) in PRIOR_B.items()},
    }
    for entry in sorted((SOURCE / "archive").glob("*.json")):
        meta = json.loads(entry.read_text())
        label, update = meta["label"], meta["update"]
        if update == 225 and label.split("-")[0] in ("A", "B", "E"):
            if label in references:
                raise ValueError(f"Duplicate endpoint label {label}")
            digest = meta["sha256"]
            references[label] = (entry.parent / f"{digest}.pt", digest, SIZES, FEATURES, update)
    if len(references) != 11 or INITIAL not in references:
        raise ValueError("Expected all eleven permanent references from the measured cross-play matrix")
    return references


def selective_v3(teacher, weight):
    # Select positive close-range rehearsal trajectories; apply KL only where V3 was confident.
    # Legacy features are the same client inputs and two most recent actions used by transplant.
    def loss(features, logits):
        with torch.no_grad():
            legacy = torch.cat((features[:, :30], features[:, OBSERVATION_SIZE:]), dim=-1)
            target, _, _ = teacher(legacy, None)
        kls, masks = [], []
        for expected, actual in zip(target.split(HEADS, dim=-1),
                                    logits[:, :sum(HEADS)].split(HEADS, dim=-1), strict=True):
            expected = expected.log_softmax(-1)
            probs = expected.exp()
            kls.append((probs * (expected - actual.log_softmax(-1))).sum(-1))
            masks.append(probs.amax(-1) >= .8)
        return weight * (torch.stack(kls) * torch.stack(masks)).mean()

    def select(rows):
        eligible = [r["stratum"] == "rehearsal" and r["win"] for r in rows]
        return eligible, loss

    return select


def log(output, event, **fields):
    row = json.dumps(dict(event=event, **fields))
    with (output / "progress.jsonl").open("a") as stream:
        stream.write(row + "\n")
    print(row, flush=True)


def refresh_weights(pool, output, current, roster, refresh, check):
    results = {}
    jobs = tuple(sparring(refresh))
    for label, snapshot in roster.items():
        rows = list(pool.evaluate(current, jobs, True, check, rival_snapshot=snapshot))
        for row in rows:
            assert_return(row)
        outcomes = Counter("timeout" if row["timeout"] else "win" if row["win"] else "loss" for row in rows)
        results[label] = tuple(outcomes[k] for k in ("win", "loss", "timeout"))
    return results, historical_weights(roster, results)


def report_score(output, label, update):
    # Equal weight to sampled close retention and sampled generalization.
    groups = {"anchor": [], "crossed": []}
    with (output / "evaluation.jsonl").open() as stream:
        for line in stream:
            row = json.loads(line)
            if row["policy"] == label and row["update"] == update and row["mode"] == "sampled" and row["stratum"] in groups:
                groups[row["stratum"]].append(row["win"])
    scores = {name: mean(wins) for name, wins in groups.items()}
    return mean(scores.values()), scores


def run(args):
    start = monotonic()
    deadline = start + args.seconds
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    torch.manual_seed(0)
    catalog = checkpoint_catalog()
    pinned = {label: verified_snapshot(*entry[:4]) for label, entry in catalog.items()}
    output = args.output
    output.mkdir(parents=True, exist_ok=False)
    for label, (path, digest, _, _, update) in catalog.items():
        meta = archive_checkpoint(output / "archive", path, label=label, update=update)
        if meta["sha256"] != digest:
            raise ValueError(f"Checkpoint changed while archiving: {label}")
    initial = load_snapshot(pinned[INITIAL]).requires_grad_(True)
    temperatures = torch.load(catalog[INITIAL][0], weights_only=True, map_location="cpu")["temperatures"]
    arm = Arm("League", args.seed, 0., initial, torch.optim.Adam(initial.parameters(), lr=LR), Random(args.seed))
    retention = selective_v3(load_snapshot(pinned["FrozenV3"]), args.distill) if args.distill else None
    with (SOURCE / "evaluation.jsonl").open() as stream:
        results = matrix_results(map(json.loads, stream), INITIAL, (p for p in pinned if p != INITIAL))
    initial_rivals = {name: data for name, data in pinned.items() if name != INITIAL}
    weights = historical_weights(initial_rivals, results)
    roster = dict(initial_rivals)
    manifest = dict(seed=args.seed, horizon_seconds=args.seconds, max_updates=args.updates, workers=WORKERS,
                    bouts_per_update=BOUTS, gamma=1., reward="terminal", mixes=dict(scripts=.35, current=.25,
                    historical=.20, rehearsal=.20), historical_mode="sampled", final_promotion_holdout=False,
                    initial=INITIAL, initial_sha256=catalog[INITIAL][1], reset_optimizer=True,
                    kit_caps=KIT_CAP, calibrated_probability_per_eligible_script=1/6, retention_weight=args.distill,
                    checkpoint_every=CHECKPOINT_EVERY, evaluate_every=EVALUATE_EVERY, recent_limit=RECENT_LIMIT,
                    stagnation_gain=MIN_GAIN, stagnation_patience=PATIENCE, stagnation_min_updates=MIN_UPDATES,
                    references={name: d[1] for name, d in catalog.items()})
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    log(output, "start", **manifest)
    log(output, "weights", update=0, results=results, weights=weights)

    def check():
        if monotonic() >= deadline - 5:
            raise Deadline

    def checkpoint():
        arm.save(output, temperatures, reward="terminal", mixture="evolving")
        name = f"{arm.label}-{arm.updates:04d}"
        meta = archive_checkpoint(output / "archive", output / f"{name}.pt", label=name, update=arm.updates)
        log(output, "checkpoint", update=arm.updates, **{k: meta[k] for k in ("sha256", "file")})
        return name, policy_snapshot(arm.model, temperatures)

    pool = Rollouts(WORKERS, mixed_reference_snapshots())
    jobs = tuple(development())
    last_evaluated = 0
    reason = "update_limit"
    recent = {}
    milestones = {}
    ticks = 0
    completed = False
    updating = False
    try:
        checkpoint()
        before = monotonic()
        for name in ("FrozenV3", INITIAL):
            evaluate(pool, output, pinned[name], name, jobs, check, update=0)
        best, groups = report_score(output, INITIAL, 0)
        peaks = groups.copy()
        log(output, "monitor", update=0, score=best, **groups)
        panel_time = (monotonic() - before) / 2
        final_reserve = max(45., 4 * panel_time + 20)
        stale = 0
        next_refresh = 0
        recently = []
        with (output / "training.jsonl").open("w", buffering=1) as stream:
            while arm.updates < args.updates:
                if (output / "STOP").exists():
                    reason = "stop_file"
                    break
                if monotonic() + final_reserve + max(recently[-10:], default=3.) >= deadline:
                    reason = "time_limit"
                    break
                before = monotonic()
                updating = True
                rows = train_update(arm, pool, temperatures, COHORTS, check, stream,
                                    planner=jobs_for(args.seed, arm.updates, weights), archived=roster,
                                    retention=retention)
                updating = False
                ticks += sum(row["ticks"] for row in rows)
                recently.append(monotonic() - before)
                if arm.updates % 20 == 0:
                    seconds = monotonic() - start
                    log(output, "training", update=arm.updates, ticks=ticks, seconds=round(seconds, 2),
                        cumulative_ticks_per_second=round(ticks / seconds, 1))
                if arm.updates % CHECKPOINT_EVERY == 0:
                    name, snapshot = checkpoint()
                    recent[name] = snapshot
                    if len(recent) > RECENT_LIMIT:
                        del recent[next(iter(recent))]
                if arm.updates % EVALUATE_EVERY == 0 and monotonic() + final_reserve + 2 * panel_time + 20 < deadline:
                    evaluate(pool, output, snapshot, arm.label, jobs, check, update=arm.updates)
                    last_evaluated = arm.updates
                    score, groups = report_score(output, arm.label, last_evaluated)
                    if score >= best + MIN_GAIN:
                        best, stale = score, 0
                    else:
                        stale += 1
                    log(output, "monitor", update=arm.updates, score=score, best=best, stale=stale, **groups)
                    if arm.updates >= MIN_UPDATES and stale >= PATIENCE:
                        reason = "stagnation"
                        break
                    # A checkpoint can enter at the following refresh, after it stops
                    # being the exact current-policy snapshot.
                    retained = {key: value for key, value in milestones.values()}
                    ratings = {**pinned, **retained, **recent}
                    ratings.pop(name)
                    for group, value in groups.items():
                        if value >= peaks[group] + MIN_GAIN:
                            peaks[group] = value
                            milestones[group] = (name, snapshot)
                    log(output, "milestones", update=arm.updates, peaks=peaks,
                        retained={group: key for group, (key, _) in milestones.items()})
                    results, weights = refresh_weights(pool, output, snapshot, ratings, next_refresh, check)
                    next_refresh += 1
                    roster = ratings
                    log(output, "weights", update=arm.updates, results=results, weights=weights)
        name, snapshot = checkpoint()
        if arm.updates != last_evaluated:
            evaluate(pool, output, snapshot, arm.label, jobs, check, update=arm.updates)
        for label in ("FrozenV3", "FrozenV4", "FrozenApproach", INITIAL):
            evaluate(pool, output, snapshot, arm.label, tuple(sparring(0, final=True)), check,
                     update=arm.updates, rival=label, rival_snapshot=pinned[label])
        completed = True
    except Deadline:
        reason = "deadline"
        if not updating:
            checkpoint()
    finally:
        pool.close()
        log(output, "done", reason=reason, update=arm.updates, ticks=ticks,
            evaluation_complete=completed, seconds=round(monotonic() - start, 2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--seed", default=SEED, type=int)
    parser.add_argument("--seconds", default=3600, type=int)
    parser.add_argument("--updates", default=20_000, type=int)
    parser.add_argument("--distill", default=0., type=float, help="Optional confident legacy-head V3 KL coefficient")
    args = parser.parse_args()
    if not 1 <= args.seconds <= 3600 or args.updates < 1 or not 0 <= args.distill <= .1:
        parser.error("Use a positive update budget, at most 3600 seconds and a distillation weight in [0, .1].")
    signal(SIGALRM, expired)
    alarm(args.seconds)
    try:
        run(args)
    finally:
        alarm(0)


if __name__ == "__main__":
    main()
