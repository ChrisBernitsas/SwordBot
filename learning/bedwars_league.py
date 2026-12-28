"""Matched scripted versus current-policy league pilot using terminal reward."""

import argparse
from collections import Counter
from dataclasses import replace
from itertools import product
import json
from pathlib import Path
from random import Random
from signal import SIGALRM, alarm, signal
from time import monotonic

import torch

from learning.bedwars_mixed import (
    ARMOR_CROSS, DEV_SEED_BASE, DISTANCE_BANDS, HISTORICAL, MixedJob, REHEARSAL, RTT_RANGES,
    TRAIN_SEED_BASE, mixed_job, reference_paths,
)
from learning.bedwars_reward_study import Arm, Deadline, assert_return, expired, metrics, train_update
from learning.bedwars_rollout import (
    COHORT_SIZE, CURRENT, Rollouts, load_snapshot, mixed_reference_snapshots, policy_snapshot,
)
from learning.bedwars_train import LR, transplant
from learning.scripted_population import PILOT_STYLES, TRAIN_STYLES

SEEDS = (61011, 63377)
WORKERS = 8
COHORTS = 8
BOUTS = COHORTS * COHORT_SIZE
PILOT_BASE = DEV_SEED_BASE + 40_000
CHECKPOINT_INTERVAL = 50
TRAIN_POOLS = {"scripted": tuple(TRAIN_STYLES), "replacement": tuple(TRAIN_STYLES),
               "historical": HISTORICAL, "rehearsal": REHEARSAL}


def training_plan(seed, update, *, self_play, focus_rehearsal=None, historical=None, scripted=None):
    # Fractional historical/rehearsal counts balance over each five-update block.
    fifth = ((update + 1) * BOUTS // 5) - (update * BOUTS // 5)
    schedule = (["historical"] * fifth + ["rehearsal"] * fifth + ["replacement"] * (BOUTS // 4)
                + ["scripted"] * (BOUTS - 2 * fifth - BOUTS // 4))
    seats = [0, 1] * (BOUTS // 2)
    order = Random(seed * 1_000_003 + update)
    order.shuffle(schedule)
    order.shuffle(seats)
    focus = set()
    if focus_rehearsal is not None:
        seen = update * BOUTS // 5
        count = (seen + fifth) // 2 - seen // 2
        eligible = [i for i, stratum in enumerate(schedule) if stratum == "rehearsal"]
        focus = set(Random((seed * 1_000_003 + update) ^ 0x68A4).sample(eligible, count))
    planned = enumerate(zip(schedule, seats, strict=True))

    def jobs(rng):
        batch = []
        for _ in range(COHORT_SIZE):
            index, (stratum, seat) = next(planned)
            episode_seed = TRAIN_SEED_BASE + rng.randrange(1 << 52)
            rival_rng = Random(episode_seed ^ 0x29A63F)
            if stratum == "historical" and historical is not None:
                opponent = rival_rng.choices(tuple(historical), tuple(historical.values()))[0]
            elif stratum == "scripted" and scripted is not None:
                opponent = rival_rng.choice(scripted)
            else:
                opponent = rival_rng.choice(TRAIN_POOLS[stratum])
            if stratum == "replacement" and self_play:
                stratum, opponent = "self-play", CURRENT
            elif stratum == "replacement":
                stratum = "scripted"
            job = mixed_job(episode_seed, seat, stratum, opponent, record_behavior=True)
            batch.append(focus_rehearsal(job) if index in focus else job)
        return batch

    return jobs


def panel():
    # Pilot-only scripts and seed bank. Promotion opponents and seeds stay sealed.
    rivals = (*PILOT_STYLES, "BlockTrade", *REHEARSAL, *HISTORICAL)
    for i, (style, band, armor, latency) in enumerate(product(rivals, DISTANCE_BANDS, ARMOR_CROSS, RTT_RANGES)):
        for seat in (0, 1):
            yield MixedJob(PILOT_BASE + i, seat, style, "crossed", band, armor, latency,
                           (25, 70, 105)[i % 3], record_behavior=True)
    for style in (*REHEARSAL, "Counterstep"):
        for i in range(48):
            for seat in (0, 1):
                yield MixedJob(PILOT_BASE + 1_000 + i, seat, style, "anchor", "close",
                               ("diamond", "diamond"), ((0, 75), (0, 75)), 40,
                               ((20., 20.), (20., 20.)), record_behavior=True)


def head_to_head():
    for i, (band, armor, latency) in enumerate(product(DISTANCE_BANDS, ARMOR_CROSS, RTT_RANGES)):
        for seat in (0, 1):
            yield MixedJob(PILOT_BASE + 2_000 + i, seat, CURRENT, "head-to-head",
                           band, armor, latency, (25, 70, 105)[i % 3], record_behavior=True)


def evaluate(pool, output, snapshot, policy, jobs, check, *, update, rival=None, rival_snapshot=None):
    with (output / "evaluation.jsonl").open("a") as stream:
        for sampled in (False, True):
            mode = "sampled" if sampled else "greedy"
            rows = []
            mode_jobs = tuple(replace(j, rival_sampled=sampled) if j.rival in (*HISTORICAL, CURRENT) else j
                              for j in jobs)
            for row in pool.evaluate(snapshot, mode_jobs, sampled, check, rival_snapshot=rival_snapshot):
                assert_return(row)
                rows.append(row)
                stream.write(json.dumps(dict(row, policy=policy, mode=mode, update=update, rival_policy=rival)) + "\n")
            if len(rows) != len(jobs):
                raise AssertionError("incomplete evaluation")
            print(json.dumps(dict(event="evaluation", policy=policy, rival=rival, mode=mode, update=update,
                                  **metrics(rows))), flush=True)


def verify_pair(first, second):
    def indexed(rows):
        return {row["seed"]: row for row in rows}

    first, second = indexed(first), indexed(second)
    if set(first) != set(second) or len(first) != BOUTS:
        raise AssertionError("mismatched training seeds")
    shared = ("side", "band", "armor", "rtt", "starting_health", "armor_points", "weapons")
    for seed, a in first.items():
        b = second[seed]
        if any(a[key] != b[key] for key in shared):
            raise AssertionError("changed geometry, slot or equipment between arms")
        if b["style"] != CURRENT and (a["stratum"], a["style"]) != (b["stratum"], b["style"]):
            raise AssertionError("changed a common training opponent")


def run(args):
    start = monotonic()
    deadline = start + args.seconds

    def check():
        if monotonic() >= deadline - 8:
            raise Deadline

    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    torch.manual_seed(0)
    args.output.mkdir(parents=True, exist_ok=False)
    v3_path, _ = reference_paths()
    state = torch.load(v3_path, weights_only=True, map_location="cpu")
    v3, initial = transplant(state)
    temperatures = (*state["temperatures"], 1., 1.)
    initial_snapshot = policy_snapshot(initial, temperatures)
    torch.save(dict(policy=initial.state_dict(), temperatures=temperatures), args.output / "initial.pt")
    jobs = tuple(panel())
    middle = tuple(job for job in jobs if Random(job.seed ^ 0x4519).randrange(5) == 0)
    manifest = dict(seeds=SEEDS, max_updates=args.updates, workers=WORKERS, bouts_per_update=BOUTS,
                    reward="undiscounted_terminal", final_holdout=False, init=str(v3_path), distillation=False,
                    dev_bouts_per_mode=len(jobs), monitoring_bouts_per_mode=len(middle),
                    wall_limit_seconds=args.seconds,
                    A=dict(scripted=.60, historical=.20, rehearsal=.20),
                    B=dict(scripted=.35, historical=.20, rehearsal=.20, current=.25))
    (args.output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps(dict(event="start", **manifest)), flush=True)

    arms = []
    for seed, name in product(SEEDS, ("A", "B")):
        model = load_snapshot(initial_snapshot).requires_grad_(True)
        arms.append(Arm(name, seed, 0., model, torch.optim.Adam(model.parameters(), lr=LR), Random(seed)))
    pool = Rollouts(WORKERS, mixed_reference_snapshots())
    matched = 0
    try:
        before = monotonic()
        for label, snapshot in (("FrozenV3", policy_snapshot(v3, state["temperatures"])), ("Initial", initial_snapshot)):
            evaluate(pool, args.output, snapshot, label, jobs, check, update=0)
        reserve = max(105., 2.85 * (monotonic() - before) + 35.)
        update_times = []
        with (args.output / "training.jsonl").open("w", buffering=1) as stream:
            for update in range(1, args.updates + 1):
                if monotonic() + reserve + max(update_times[-8:], default=15) >= deadline:
                    break
                tick = monotonic()
                for a, b in zip(arms[::2], arms[1::2], strict=True):
                    a_rows = train_update(a, pool, temperatures, COHORTS, check, stream,
                                          planner=training_plan(a.seed, a.updates, self_play=False))
                    b_rows = train_update(b, pool, temperatures, COHORTS, check, stream,
                                          planner=training_plan(b.seed, b.updates, self_play=True))
                    verify_pair(a_rows, b_rows)
                    assert Counter(row["side"] for row in b_rows) == {0: BOUTS // 2, 1: BOUTS // 2}
                    assert sum(row["style"] == CURRENT for row in b_rows) == BOUTS // 4
                matched = update
                update_times.append(monotonic() - tick)
                if update % CHECKPOINT_INTERVAL == 0:
                    for arm in arms:
                        arm.save(args.output, temperatures, reward="terminal", mixture=arm.name)
                    print(json.dumps(dict(event="checkpoint", updates=update,
                                          seconds=round(monotonic() - start, 2))), flush=True)
                if update in (100, 200) and monotonic() + reserve + 30 < deadline:
                    for arm in arms:
                        evaluate(pool, args.output, policy_snapshot(arm.model, temperatures), arm.label, middle,
                                 check, update=update)
        snapshots = {}
        for arm in arms:
            arm.save(args.output, temperatures, reward="terminal", mixture=arm.name)
            snapshots[arm.label] = policy_snapshot(arm.model, temperatures)
        for label, snapshot in snapshots.items():
            evaluate(pool, args.output, snapshot, label, jobs, check, update=matched)
        direct = tuple(head_to_head())
        for a, b in product(arms[::2], arms[1::2]):
            evaluate(pool, args.output, snapshots[a.label], a.label, direct, check, update=matched,
                     rival=b.label, rival_snapshot=snapshots[b.label])
    except Deadline:
        print(json.dumps(dict(event="deadline", updates=matched)), flush=True)
        return
    finally:
        pool.close()
    print(json.dumps(dict(event="done", updates=matched, seconds=round(monotonic() - start, 2))), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seconds", type=int, default=1080)
    parser.add_argument("--updates", type=int, default=350)
    args = parser.parse_args()
    if not 1 <= args.seconds <= 1200 or args.updates < 1:
        parser.error("Use a positive update budget and a 1–1200 second cap.")
    signal(SIGALRM, expired)
    alarm(args.seconds)
    try:
        run(args)
    finally:
        alarm(0)


if __name__ == "__main__":
    main()
