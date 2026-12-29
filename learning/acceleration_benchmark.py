"""Bounded offline timing and parity probe using frozen exploiter fixtures."""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
import cProfile
from hashlib import sha256
from itertools import islice
import json
from multiprocessing import get_context
from pathlib import Path
import pickle
from random import Random
from time import perf_counter, process_time

import torch

from learning.bedwars_rollout import COHORT_SIZE, CohortRunner, Episode, policy_snapshot
from learning.bedwars_train import FEATURES, LR
from learning.league_architecture_pilot import ACTOR_LR, initialized, replication_references
from learning.league_coordination import actors
from learning.league_critic import PrivilegedCritic
from learning.league_exploiter_jobs import TARGET, bouts
from learning.league_sequence_ppo import update
from learning.packed_rollout import PackedCohort, pack, unpack
from learning.pilot import Decision, WIDTH


def worker_init(library):
    global runner
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    if library:
        from physics import duel
        from physics.native_targeting import NativeTargeting
        duel.pick_player = NativeTargeting(library).pick
    runner = CohortRunner()


def profile_groups(probe):
    groups = defaultdict(float)
    for entry in probe.getstats():
        if isinstance(entry.code, str):
            groups["builtin_and_other"] += entry.inlinetime
            continue
        file = Path(entry.code.co_filename)
        if file.name in ("targeting.py", "native_targeting.py"):
            group = "targeting"
        elif file.name in ("scheduler.py", "timing.py", "tracking.py"):
            group = "packet_scheduling_and_tracking"
        elif file.name in ("movement.py", "collision.py", "damage.py", "attack.py",
                           "knockback.py", "duel.py", "geometry.py", "item_use.py", "_math.py"):
            group = "physics_and_duel"
        else:
            group = "builtin_and_other"
        groups[group] += entry.inlinetime
        if file.name == "bedwars_rollout.py" and entry.code.co_name == "act":
            # Inclusive CPU time, nested in the collector's simulator bucket.
            groups["historical_actor_inclusive"] += entry.totaltime
    return dict(groups)


def collect(payload, detailed=False):
    begin = perf_counter()
    snapshot, jobs, rival, batch_rivals, packed, batch_size = pickle.loads(payload)
    decoded = perf_counter()
    probe = cProfile.Profile(timer=process_time) if detailed else None
    if probe:
        probe.enable()
    rows, timings = runner.collect(snapshot, jobs, lambda: None, {TARGET: rival}, True, batch_rivals=batch_rivals, batch_size=batch_size)
    if probe:
        probe.disable()
    collected = perf_counter()
    result = pickle.dumps(pack(rows) if packed else rows, protocol=5)
    encoded = perf_counter()
    return result, timings, (decoded - begin, collected - decoded, encoded - collected), (
        profile_groups(probe) if probe else {})


def run(args):
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    _, frozen, temperatures, _ = next(x for x in actors() if x[0] == TARGET)
    actor = initialized(frozen, temperatures, False, False)
    rival = replication_references()[TARGET]
    critic = PrivilegedCritic(FEATURES)
    critic.load_state_dict(torch.load("out/critic-probe-independent-v1/pretrained.pt",
                                      weights_only=True, map_location="cpu"))
    actor_opt = torch.optim.Adam(actor.parameters(), lr=ACTOR_LR)
    critic_opt = torch.optim.Adam(critic.parameters(), lr=LR)
    snapshot = policy_snapshot(actor, temperatures)
    jobs = tuple(islice(bouts(Random(args.seed)), args.fights))
    payloads = [(snapshot, jobs[i:i + args.cohort_size], rival, args.batch_rivals, args.packed, args.cohort_size)
                for i in range(0, len(jobs), args.cohort_size)]
    aggregate = defaultdict(float)
    games = []
    parent_codec = worker_codec = worker_work = dispatch = 0.
    payload_bytes = 0
    wave_slack = 0.
    with ProcessPoolExecutor(args.workers, mp_context=get_context("spawn"),
                             initializer=worker_init, initargs=(args.library,)) as pool:
        # Warm all workers through an actual collection wave.
        warmup = [pool.submit(collect, pickle.dumps(payload, protocol=5))
                  for payload in payloads[:args.workers]]
        for future in warmup:
            future.result()
        for start in range(0, len(payloads), args.workers):
            began = perf_counter()
            packets = [pickle.dumps(p, protocol=5) for p in payloads[start:start + args.workers]]
            parent_codec += perf_counter() - began
            payload_bytes += sum(map(len, packets))
            began = perf_counter()
            futures = [pool.submit(collect, packet) for packet in packets]
            buffers = [future.result() for future in futures]
            dispatch += perf_counter() - began
            durations = [sum(times) for _, _, times, _ in buffers]
            wave_slack += max(durations) * args.workers - sum(durations)
            for data, timing, (decode, work, encode), _ in buffers:
                payload_bytes += len(data)
                began = perf_counter()
                decoded = pickle.loads(data)
                games.extend(unpack(decoded, Episode) if isinstance(decoded, PackedCohort) else decoded)
                parent_codec += perf_counter() - began
                worker_codec += decode + encode
                worker_work += work
                for key, value in timing.items():
                    aggregate[key] += value
        digest = sha256()
        behavior = sha256()
        for game in sorted(games, key=lambda g: g.row["seed"]):
            behavior.update(repr((game.row, game.actions, [(f, a, r) for f, a, _, _, r in game.trajectory],
                                  game.critic_inputs)).encode())
        hidden = torch.zeros(WIDTH)
        for game in games:
            digest.update(repr((game.row, game.actions, game.trajectory, game.critic_inputs)).encode())
        begun = perf_counter()
        for game in games:
            game.trajectory = [Decision(f, hidden, a, lp, v, r) for f, a, lp, v, r in game.trajectory]
        rehydrate = perf_counter() - begun
        # Hashing is diagnostic only and excluded from measured throughput.
        collection = dispatch + parent_codec + rehydrate
        began = perf_counter()
        optimization = update(actor, actor_opt, critic, critic_opt, games, None, args.seed)
        optimize_seconds = perf_counter() - began
        detail = {}
        if args.detailed:
            group_totals, collector_totals = defaultdict(float), defaultdict(float)
            samples = [pool.submit(collect, pickle.dumps(payload, protocol=5), True)
                       for payload in payloads[:args.workers]]
            for future in samples:
                _, timing, _, groups = future.result()
                for key, value in groups.items():
                    group_totals[key] += value
                for key, value in timing.items():
                    collector_totals[key] += value
            detail = {"profile_cpu_seconds": dict(group_totals),
                      "profiled_collector_wall_seconds": dict(collector_totals)}
    ticks = sum(game.ticks for game in games)
    return dict(fights=len(games), ticks=ticks, workers=args.workers, cohort_size=args.cohort_size,
                batched_rivals=args.batch_rivals, packed=args.packed,
                result_sha256=digest.hexdigest(), behavior_sha256=behavior.hexdigest(), collection_seconds=collection,
                rehydrate_seconds=rehydrate, ppo_seconds=optimize_seconds, ticks_s=ticks / (collection + optimize_seconds),
                worker_collector_seconds=aggregate, worker_work_seconds=worker_work,
                worker_serialization_seconds=worker_codec, parent_serialization_seconds=parent_codec,
                estimated_wave_imbalance_worker_seconds=wave_slack, payload_bytes=payload_bytes, dispatch_seconds=dispatch,
                worker_unattributed_capacity_seconds=dispatch * args.workers - worker_codec - worker_work,
                optimization=optimization, **detail)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", type=Path)
    parser.add_argument("--fights", type=int, default=192)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--seed", type=int, default=456039)
    parser.add_argument("--detailed", action="store_true")
    parser.add_argument("--batch-rivals", action="store_true")
    parser.add_argument("--packed", action="store_true")
    parser.add_argument("--cohort-size", type=int, default=COHORT_SIZE)
    args = parser.parse_args()
    if not 1 <= args.workers <= 8 or not COHORT_SIZE <= args.cohort_size <= 64 or not args.cohort_size * args.workers <= args.fights <= 384:
        parser.error("use 1–8 workers and one to 384 fights, with at least one full wave")
    print(json.dumps(run(args), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
