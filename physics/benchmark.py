"""Reproducible rollout benchmark for the unmodified Python reference simulator."""

import argparse
from collections import Counter
import cProfile
from dataclasses import dataclass
from itertools import combinations_with_replacement, zip_longest
import math
import multiprocessing
import os
from pathlib import Path
import random
import resource
import statistics
import sys
import time
import zlib

from physics.damage import PlayerDamageState, Weapon
from physics.duel import Duel, DuelConfig, PlayerSetup, TargetingYaw
from physics.movement import ClientMovement
from physics.scheduler import DuelScheduler
from physics.scripted import LEVELS, ScriptedOpponent
from physics.timing import ClientFrameClock, LinkTiming, MS_NS, TICK_NS, TickClock


_MATCHUPS = tuple(combinations_with_replacement(LEVELS, 2))
_MODES = ("direct", "causal", "latency")
_start_gate = None


@dataclass(frozen=True)
class MatchResult:
    levels: tuple[str, str]
    ticks: int
    winner: int | None
    health: tuple[float, float]
    decisions: int
    presses: int
    attempts: int
    accepted: int
    velocity_packets: int


def run_match(index: int, seed: int, max_ticks: int, mode: str, *,
              mapped_client: bool = True, mirrored_phases: bool = False,
              targeting_yaw: TargetingYaw = TargetingYaw.HEAD) -> MatchResult:
    pair = index // 2
    flip = bool(index % 2)
    levels = _MATCHUPS[pair % len(_MATCHUPS)]
    rng = random.Random(seed + pair)
    angle = rng.uniform(-math.pi, math.pi)
    stride = rng.uniform(1.6, 2.4)
    x, z = stride * math.cos(angle), stride * math.sin(angle)
    yaw = math.degrees(math.atan2(-x, z))
    armor = PlayerDamageState(armor_points=20)
    setups = (
        PlayerSetup(ClientMovement((-x, 4, -z), (0, -.0784, 0), True),
                    armor, Weapon.DIAMOND_SWORD, yaw + 15),
        PlayerSetup(ClientMovement((x, 4, z), (0, -.0784, 0), True),
                    armor, Weapon.DIAMOND_SWORD, yaw + 180 - 15),
    )
    opponent_seeds = rng.getrandbits(48), rng.getrandbits(48)
    if flip:
        levels, setups, opponent_seeds = levels[::-1], setups[::-1], opponent_seeds[::-1]
    duel = Duel(*setups, seed=seed + pair, config=DuelConfig(max_ticks=max_ticks, targeting_yaw=targeting_yaw))
    opponents = tuple(ScriptedOpponent(level, seed=s) for level, s in zip(levels, opponent_seeds))
    decisions = presses = attempts = accepted = velocity_packets = 0

    def act(player, observation):
        nonlocal decisions, presses
        action = opponents[player].act(observation)
        decisions += 1
        presses += action.attack_presses
        return action

    phases = tuple(rng.sample(range(TICK_NS), 2)) if mirrored_phases else (0, 0)
    order = (1, 0) if mirrored_phases and flip else (0, 1)
    if mode == "latency":
        if not mirrored_phases:
            phases = (3 * MS_NS, 17 * MS_NS)
        clocks = (ClientFrameClock(TickClock(phases[0], 16 * MS_NS, jitter_ns=2 * MS_NS)),
                  ClientFrameClock(TickClock(phases[1], 33 * MS_NS, jitter_ns=3 * MS_NS), 80 * MS_NS, .01))
        links = (LinkTiming(15 * MS_NS, 5 * MS_NS, 4 * MS_NS, 2 * MS_NS),
                 LinkTiming(45 * MS_NS, 30 * MS_NS, 8 * MS_NS, 5 * MS_NS))
        if flip:
            clocks, links = clocks[::-1], links[::-1]
        scheduler = DuelScheduler(duel, client_clocks=clocks, links=links,
                                  server_clock=TickClock(jitter_ns=2 * MS_NS), timing_seed=seed + pair,
                                  mapped_client=mapped_client, client_order=order)
    elif mode == "causal":
        if mirrored_phases and flip:
            phases = phases[::-1]
        scheduler = DuelScheduler(duel, client_clocks=tuple(TickClock(phase) for phase in phases),
                                  timing_seed=seed + pair, mapped_client=mapped_client, client_order=order)
    else:
        scheduler = None

    def scheduled_act(player, _, observation):
        return act(player, observation)

    while duel.outcome is None:
        if scheduler is None:
            result = duel.step(act(0, duel.observe(0)), act(1, duel.observe(1)))
        else:
            result = scheduler.step_observed(scheduled_act).server
        for hit in result.attacks:
            attempts += 1
            accepted += hit.damage.accepted
            velocity_packets += hit.velocity is not None
    health = tuple(state.damage.health for state in duel.server)
    return MatchResult(levels, result.tick, duel.outcome.winner, health, decisions, presses,
                       attempts, accepted, velocity_packets)


@dataclass
class WorkerResult:
    matches: list[MatchResult]
    started: float
    finished: float
    cpu_seconds: float
    peak_rss_bytes: int


def _initialize(start_gate):
    global _start_gate
    _start_gate = start_gate


def _worker(indices, seed, max_ticks, mode, profile, variant):
    run_match(0, seed, min(max_ticks, 80), mode, **variant)
    if _start_gate is not None:
        _start_gate.wait(timeout=90)
    profiler = cProfile.Profile() if profile else None
    started = time.perf_counter()
    cpu_started = time.process_time()
    if profiler:
        profiler.enable()
    matches = [run_match(index, seed, max_ticks, mode, **variant) for index in indices]
    if profiler:
        profiler.disable()
    cpu = time.process_time() - cpu_started
    finished = time.perf_counter()
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if profiler:
        profiler.dump_stats(str(profile))
    return WorkerResult(matches, started, finished, cpu, peak if sys.platform == "darwin" else peak * 1024)


def benchmark(mode, episodes, workers, seed, max_ticks, profile=None, *, mapped_client=True, mirrored_phases=False,
              targeting_yaw=TargetingYaw.HEAD):
    variant = dict(mapped_client=mapped_client, mirrored_phases=mirrored_phases, targeting_yaw=targeting_yaw)
    if workers == 1:
        return [_worker(range(episodes), seed, max_ticks, mode, profile, variant)]
    context = multiprocessing.get_context("spawn")
    with context.Pool(workers, initializer=_initialize, initargs=(context.Barrier(workers),)) as pool:
        return pool.starmap(_worker, ((range(i, episodes, workers), seed, max_ticks, mode, None,
                                       variant) for i in range(workers)))


def report(results, *, detailed):
    # Workers receive round-robin indices. Recover episode order for comparisons across worker counts.
    matches = [match for group in zip_longest(*(result.matches for result in results))
               for match in group if match is not None]
    signature = f"{zlib.crc32(repr(matches).encode()):08x}"
    wall = max(result.finished for result in results) - min(result.started for result in results)
    cpu = sum(result.cpu_seconds for result in results)
    steps = sum(match.ticks for match in matches)
    decisions = sum(match.decisions for match in matches)
    rss = [result.peak_rss_bytes / 2**20 for result in results]
    print(f"workers={len(results)} steps={steps} wall={wall:.3f}s steps/s={steps / wall:.0f} "
          f"decisions/s={decisions / wall:.0f} CPU cores={cpu / wall:.2f} "
          f"host CPU={cpu / wall / (os.cpu_count() or 1):.1%} "
          f"RSS MiB sum/max={sum(rss):.1f}/{max(rss):.1f} outcome digest={signature}")
    if detailed:
        winners = Counter(match.winner for match in matches)
        ticks = statistics.mean(match.ticks for match in matches)
        health = statistics.mean(sum(match.health) / 2 for match in matches)
        print(f"episodes={len(matches)} wins A/B={winners[0]}/{winners[1]} timeouts={winners[None]} "
              f"mean ticks={ticks:.2f} mean final HP/player={health:.2f}")
        equal = Counter(m.winner for m in matches if m.levels[0] == m.levels[1])
        disagreement = sum(a.winner != (None if b.winner is None else 1 - b.winner)
                           for a, b in zip(matches[::2], matches[1::2]))
        print(f"same-level slot A/B/draw={equal[0]}/{equal[1]}/{equal[None]} "
              f"swapped-pair outcome disagreements={disagreement}/{len(matches) // 2}")
        print(" ".join(f"{name}={sum(getattr(match, name) for match in matches)}"
                       for name in ("presses", "attempts", "accepted", "velocity_packets")))
        for first, second in _MATCHUPS:
            grouped = [match for match in matches if match.levels in ((first, second), (second, first))]
            if grouped:
                won = Counter(match.levels[match.winner] for match in grouped if match.winner is not None)
                draws = sum(match.winner is None for match in grouped)
                print(f"{first}/{second} n={len(grouped)} wins={dict(won)} timeouts={draws} "
                      f"mean ticks={statistics.mean(m.ticks for m in grouped):.1f}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=_MODES, default="causal")
    parser.add_argument("--episodes", type=int, default=320)
    parser.add_argument("--max-ticks", type=int, default=360)
    parser.add_argument("--workers", type=int, nargs="+", default=[1])
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--seed", type=int, default=19)
    parser.add_argument("--client-model", choices=("legacy", "mapped"), default="mapped")
    parser.add_argument("--targeting-yaw", choices=tuple(mode.value for mode in TargetingYaw), default="head",
                        help="yaw source for the mapped scheduled client's entity pick")
    parser.add_argument("--mirrored-phases", action="store_true",
                        help="assign independent seeded phases and mirror timing streams with each setup")
    parser.add_argument("--profile", type=Path)
    args = parser.parse_args()
    if (min(args.episodes, args.max_ticks, args.repeat, *args.workers) < 1
            or max(args.workers) > args.episodes):
        parser.error("positive counts required and workers must not exceed episodes")
    if args.profile and (args.workers != [1] or args.repeat != 1):
        parser.error("--profile requires a single 1-worker run")
    if args.mode == "direct" and args.mirrored_phases:
        parser.error("mirrored phases require a scheduler")
    if args.targeting_yaw == "body" and (args.mode == "direct" or args.client_model != "mapped"):
        parser.error("--targeting-yaw body applies to the mapped scheduled client")
    print(f"mode={args.mode} client_model={args.client_model} targeting_yaw={args.targeting_yaw} "
          f"mirrored_phases={args.mirrored_phases} episodes={args.episodes} max_ticks={args.max_ticks} seed={args.seed}",
          flush=True)
    for workers in args.workers:
        for repeat in range(args.repeat):
            results = benchmark(args.mode, args.episodes, workers, args.seed, args.max_ticks, args.profile,
                                mapped_client=args.client_model == "mapped", mirrored_phases=args.mirrored_phases,
                                targeting_yaw=TargetingYaw(args.targeting_yaw))
            report(results, detailed=repeat == 0 and workers == args.workers[0])


if __name__ == "__main__":
    main()
