"""Matched equipment rehearsal and self-play replication on fresh seeds."""

import argparse
from collections import Counter
from dataclasses import replace
import hashlib
from itertools import combinations, product
import json
from pathlib import Path
from random import Random
from signal import SIGALRM, alarm, signal
from time import monotonic

import torch

from learning.action_study import FeedForward, SIZE
from learning.bedwars_league import (
    BOUTS, COHORTS, WORKERS, evaluate, head_to_head, panel, training_plan, verify_pair,
)
from learning.bedwars_mixed import DEV_SEED_BASE, HISTORICAL, MixedJob, RTT_RANGES, reference_paths
from learning.bedwars_reward_study import Arm, Deadline, expired, train_update
from learning.bedwars_rollout import CURRENT, Rollouts, load_snapshot, mixed_reference_snapshots, policy_snapshot
from learning.bedwars_space import LOADOUT
from learning.bedwars_train import FEATURES, LR, SIZES, transplant
from learning.curriculum_env import HEADS
from learning.league_archive import archive_checkpoint
from learning.scripted_population import PILOT_STYLES
from physics.equipment import BEDWARS_ARMOR, FULL_DIAMOND

SEEDS = (71069, 73907)
ARMS = ("A", "B", "E")
BASE = DEV_SEED_BASE + 70_000
V4 = Path("out/engagement-baselines/v4.pt")
V4_SHA256 = "bfd24fc964cb158e1637cb8e25014c4432bbfeb2c72c7e56615ccbb6bbe739c2"
PRIOR_B = {
    "PriorB-61011": (Path("out/bedwars-league-pilot-v2/B-61011-0350.pt"),
                     "9b039f2582494b7be749d9bf717ffb2cb18293162015e1657341f336b03602b9"),
    "PriorB-63377": (Path("out/bedwars-league-pilot-v2/B-63377-0350.pt"),
                     "f317fd5c1311cbd68d47ddca2117d344916042b20f042d485e813379e2fe9fec"),
}
SEVERITIES = ("mild", "moderate", "severe")
ARMOR_PAIRS = {
    name: tuple((a, b) for a, b in product(BEDWARS_ARMOR, repeat=2) if low <= b.points - a.points <= high)
    for name, (low, high) in zip(SEVERITIES, ((1, 3), (4, 6), (7, 13)), strict=True)
}
ARMOR_PAIRS["severe"] = tuple((a, FULL_DIAMOND) for a in BEDWARS_ARMOR)


def equip(job, severity=None):
    rng = Random(job.seed ^ 0xB40334EEC)
    if severity is None:
        severity = rng.choices(SEVERITIES, (30, 45, 25))[0]
    own, rival = rng.choice(ARMOR_PAIRS[severity])
    swords = LOADOUT.weapon_choices
    own_weapon, rival_weapon = (rng.choice(tuple(combinations(swords, 2))) if severity == "severe"
                                else (rng.choice(swords),) * 2)
    return replace(job, equipment_override=((own, own_weapon), (rival, rival_weapon)), equipment_focus=severity)


def development_panel():
    # The archived references are sampled separately in the full cross-play matrix.
    for job in panel():
        if job.rival not in HISTORICAL:
            yield replace(job, seed=BASE + (job.seed - (DEV_SEED_BASE + 40_000)))
    rivals = ("Easy", "Medium", "Max", "Fixed", *PILOT_STYLES)
    cells = product(SEVERITIES, rivals, ("close", "approach"), RTT_RANGES)
    for i, (severity, style, band, latency) in enumerate(cells):
        for seat in (0, 1):
            yield equip(MixedJob(BASE + 3_000 + i, seat, style, "severity", band, ("mixed", "mixed"),
                                 latency, (25, 70, 105)[i % 3], record_behavior=True), severity)


def crossplay_jobs():
    # Reverse both asymmetric RTT orientations and omit the one nonsymmetric range.
    return tuple(replace(job, seed=BASE + 6_000 + i // 2)
                 for i, job in enumerate(head_to_head()) if job.rtt in RTT_RANGES[:3])


def verify_equipment_pair(b_rows, e_rows):
    b = {r["seed"]: r for r in b_rows}
    e = {r["seed"]: r for r in e_rows}
    if len(b) != BOUTS or b.keys() != e.keys():
        raise AssertionError("unmatched pilot scenarios")
    for seed, row in b.items():
        replacement = e[seed]
        common = ("stratum", "style", "side", "band", "rtt", "starting_health")
        if not replacement.get("equipment_focus"):
            common += ("armor", "armor_points", "weapons")
        elif replacement["stratum"] != "rehearsal":
            raise AssertionError("targeted kits escaped the rehearsal allocation")
        if any(row[k] != replacement[k] for k in common):
            raise AssertionError("equipment pilot changed a matched non-equipment condition")


def archive_arm(arm, directory, temperatures):
    arm.save(directory, temperatures, reward="terminal", mixture=arm.name)
    path = directory / f"{arm.label}-{arm.updates:04d}.pt"
    archive_checkpoint(directory / "archive", path, label=arm.label, update=arm.updates)


def verified_snapshot(path, digest, heads, features):
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Checkpoint SHA-256 mismatch at {path}")
    state = torch.load(path, weights_only=True, map_location="cpu")
    model = FeedForward(heads, input_features=features, temperatures=state["temperatures"])
    model.load_state_dict(state["policy"])
    return policy_snapshot(model, state["temperatures"])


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
    legacy_path, _ = reference_paths()
    state = torch.load(legacy_path, weights_only=True, map_location="cpu")
    _, initial = transplant(state)
    temperatures = (*state["temperatures"], 1., 1.)
    initial_snapshot = policy_snapshot(initial, temperatures)
    torch.save(dict(policy=initial.state_dict(), temperatures=temperatures), args.output / "initial.pt")
    original = mixed_reference_snapshots()
    archived = dict(zip(HISTORICAL, original, strict=True))
    archived["FrozenV4"] = verified_snapshot(V4, V4_SHA256, HEADS, SIZE)
    archived.update({name: verified_snapshot(path, digest, SIZES, FEATURES)
                     for name, (path, digest) in PRIOR_B.items()})
    jobs = tuple(development_panel())
    monitor = tuple(j for j in jobs if Random(j.seed ^ 0xA863).randrange(5) == 0)
    direct = crossplay_jobs()
    manifest = dict(seeds=SEEDS, arms=ARMS, max_updates=args.updates, workers=WORKERS, bouts_per_update=BOUTS,
                    reward="undiscounted_terminal", final_holdout=False, weighting_active=False,
                    dev_bouts_per_mode=len(jobs), monitor_bouts_per_mode=len(monitor),
                    matrix_bouts_per_mode=len(direct), wall_limit_seconds=args.seconds,
                    A=dict(scripted=.60, historical=.20, rehearsal=.20),
                    B=dict(scripted=.35, historical=.20, rehearsal=.20, self_play=.25),
                    E=dict(scripted=.35, historical=.20, rehearsal=.10, equipment_rehearsal=.10, self_play=.25))
    (args.output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps(dict(event="start", **manifest)), flush=True)
    arms = []
    for seed, name in product(SEEDS, ARMS):
        model = load_snapshot(initial_snapshot).requires_grad_(True)
        arms.append(Arm(name, seed, 0., model, torch.optim.Adam(model.parameters(), lr=LR), Random(seed)))
    pool = Rollouts(WORKERS, original)
    matched = 0
    try:
        before = monotonic()
        evaluate(pool, args.output, archived["FrozenV3"], "FrozenV3", jobs, check, update=0)
        evaluate(pool, args.output, initial_snapshot, "Initial", monitor, check, update=0)
        reserve = max(175., 7.75 * (monotonic() - before) + 65.)
        update_times = []
        with (args.output / "training.jsonl").open("w", buffering=1) as stream:
            for update in range(1, args.updates + 1):
                if monotonic() + reserve + max(update_times[-8:], default=15) >= deadline:
                    break
                tick = monotonic()
                for i in range(0, len(arms), len(ARMS)):
                    a, b, e = arms[i:i + len(ARMS)]
                    rows = [
                        train_update(arm, pool, temperatures, COHORTS, check, stream, planner=training_plan(
                            arm.seed, arm.updates, self_play=arm.name != "A",
                            focus_rehearsal=equip if arm.name == "E" else None))
                        for arm in (a, b, e)
                    ]
                    verify_pair(rows[0], rows[1])
                    verify_equipment_pair(rows[1], rows[2])
                    for batch, expected in zip(rows, (0, BOUTS // 4, BOUTS // 4), strict=True):
                        if Counter(r["side"] for r in batch) != {0: BOUTS // 2, 1: BOUTS // 2}:
                            raise AssertionError("unbalanced slots")
                        if sum(r["style"] == CURRENT for r in batch) != expected:
                            raise AssertionError("unmatched self-play quota")
                matched = update
                update_times.append(monotonic() - tick)
                if update % 50 == 0:
                    for arm in arms:
                        archive_arm(arm, args.output, temperatures)
                    print(json.dumps(dict(event="checkpoint", updates=update,
                                          seconds=round(monotonic() - start, 2))), flush=True)
                if update in (75, 150) and monotonic() + reserve + 40 < deadline:
                    for arm in arms:
                        evaluate(pool, args.output, policy_snapshot(arm.model, temperatures), arm.label, monitor,
                                 check, update=update)
        snapshots = {}
        for arm in arms:
            archive_arm(arm, args.output, temperatures)
            snapshots[arm.label] = policy_snapshot(arm.model, temperatures)
        for label, snapshot in snapshots.items():
            evaluate(pool, args.output, snapshot, label, jobs, check, update=matched)
        for (name, one), (rival, other) in combinations((*archived.items(), *snapshots.items()), 2):
            evaluate(pool, args.output, one, name, direct, check, update=matched, rival=rival, rival_snapshot=other)
    except Deadline:
        print(json.dumps(dict(event="deadline", updates=matched)), flush=True)
        return
    finally:
        pool.close()
    print(json.dumps(dict(event="done", updates=matched, seconds=round(monotonic() - start, 2))), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seconds", type=int, default=1200)
    parser.add_argument("--updates", type=int, default=225)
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
