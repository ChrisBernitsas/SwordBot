"""Deferred isolated V2 PPO collection and optimizer benchmark; no model files are written."""

import argparse
from collections import defaultdict
from dataclasses import replace
import json
from pathlib import Path
from random import Random
import resource
import subprocess
import sys
from time import perf_counter

import torch

from learning.bedwars_rollout import load_snapshot
from learning.bedwars_train import FEATURES, LR, SIZES
from learning.combat_space import CombatSpec
from learning.league_architecture import LeagueActor
from learning.league_sequence_ppo import update
from learning.native_rollout import play_native
from learning.nextgen_rollout import Critic, Game, play_cohort
from learning.sustained_v2 import new_actor, scenario_job
from physics.native_event_wave import validate_library


def peak_mib():
    scale = 1 if sys.platform == "darwin" else 1024
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * scale / (1024 ** 2)


def benchmark(args, backend, width):
    torch.set_num_threads(args.threads)
    torch.manual_seed(args.seed)
    spec = CombatSpec(3, 30, history=10)
    actor, critic = new_actor(spec), Critic(FEATURES)
    if args.actor:
        saved = torch.load(args.actor, map_location="cpu", weights_only=True)
        if "actor" in saved:
            if saved["schema"] != spec.manifest():
                raise ValueError("V2 checkpoint schema differs from the benchmark schema")
            actor.load_state_dict(saved["actor"])
            critic.load_state_dict(saved["critic"])
        else:
            actor.load_state_dict(saved)
    opt = torch.optim.Adam(actor.parameters(), lr=1e-4)
    critic_opt = torch.optim.Adam(critic.parameters(), lr=LR)
    archive = (load_snapshot(args.historical.read_bytes()) if args.historical else
               LeagueActor(SIZES, temperatures=(1.,)*len(SIZES), input_features=FEATURES).eval())
    archived = {"Archive": archive}
    roster = ("Self", "Archive", "Max", "Fixed", "Self", "Archive", "Counterstep", "BlockTrade")
    for repeat in range(args.repeats):
        begin = perf_counter()
        base = args.seed + repeat * (1 << 32)
        jobs = [replace(scenario_job(base+i, (i//len(roster)+i)%2, roster[i%len(roster)], rng=Random(base+i)),
                        tick_limit=args.tick_limit) for i in range(width)]
        games = [Game(j, actor, archived, other=actor if j.rival == "Self" else None,
                      training=True, measure=False) for j in jobs]
        profile = defaultdict(float)
        profile["game_setup_s"] = perf_counter() - begin
        if backend == "native":
            bouts = play_native(args.library, games, profile=profile)
        else:
            bouts = play_cohort(games, profile=profile)
        collection = perf_counter() - begin
        collect_peak = peak_mib()
        begin = perf_counter()
        audit = []
        fit = update(actor, opt, critic, critic_opt, [b for b in bouts if b.trajectory], None,
                     seed=base, optimizer_audit=audit)
        ppo = perf_counter() - begin
        ticks = sum(b.row["ticks"] for b in bouts)
        decisions = sum(len(b.trajectory) for b in bouts)
        profile["inference_total_s"] = profile["v2_inference_s"] + profile["historical_inference_s"]
        if backend == "python":
            profile["reference_excluding_historical_s"] = (
                profile["reference_advance_s"] - profile["historical_inference_s"])
        print(json.dumps(dict(backend=backend, width=width, repeat=repeat, ticks=ticks, decisions=decisions,
                              collection_s=collection, ppo_s=ppo, phase_s=profile,
                              collection_ticks_per_s=ticks/collection, training_ticks_per_s=ticks/(collection+ppo),
                              learner_decisions_per_s=decisions/(collection+ppo),
                              peak_after_collection_mib=collect_peak, peak_after_ppo_mib=peak_mib(),
                              fights_ended_by_timeout=sum(b.row["timeouts"] for b in bouts),
                              grad_norm=sum(x[0] for x in audit)/len(audit), optimizer=fit)), flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--library", type=Path)
    p.add_argument("--widths", nargs="+", type=int, default=(32, 128, 512, 1024, 2048))
    p.add_argument("--backends", nargs="+", default=("python", "native"), choices=("python", "native"))
    p.add_argument("--tick-limit", type=int, default=300)
    p.add_argument("--repeats", type=int, default=1, help="complete collect/update cycles per cell")
    p.add_argument("--threads", type=int, default=1)
    p.add_argument("--seed", type=int, default=96107241)
    p.add_argument("--actor", type=Path, help="optional sustained V2 checkpoint or matching raw actor state")
    p.add_argument("--historical", type=Path, help="optional V1 policy_snapshot artifact for the archive slots")
    p.add_argument("--cell", choices=("python", "native"), help=argparse.SUPPRESS)
    args = p.parse_args()
    if min(*args.widths, args.tick_limit, args.threads, args.repeats) <= 0 or args.seed < 0:
        p.error("width, tick, thread and repeat counts must be positive, and seed nonnegative")
    if "native" in ((args.cell,) if args.cell else args.backends):
        if not args.library or not args.library.is_file():
            p.error("native cells require a built --library")
        validate_library(args.library)
    if args.cell:
        if len(args.widths) != 1:
            p.error("a benchmark child runs exactly one width")
        benchmark(args, args.cell, args.widths[0])
        return
    for width in args.widths:
        for backend in args.backends:
            # Isolate allocator high-water marks and start each cell at identical weights.
            subprocess.run([sys.executable, "-B", "-m", __spec__.name, *sys.argv[1:],
                            "--widths", str(width), "--cell", backend], check=True)


if __name__ == "__main__":
    main()
