"""Benchmark production-sized late-league PPO updates without writing models."""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
import json
from multiprocessing import get_context
from pathlib import Path
from time import perf_counter

import torch

from learning.bedwars_rollout import load_snapshot
from learning.combat_space import CombatSpec
from learning.league_sequence_ppo import update
from learning.native_ppo_benchmark import peak_mib
from learning.nextgen_pilot import references, state_bytes
from learning.sustained_resume import read_resume
from learning.sustained_v2 import Lineage, collect, collect_native, complete_evaluations, initialize, recover_legacy


def benchmark(args, backend, resume, spec, snapshots, pool):
    config = resume.config
    states = resume.states
    runner = Lineage(states[0]["seed"], spec, states[0]["critic"], 1, 1, 1)
    saved = states[0] if resume.rng is not None else recover_legacy(
        states[0], resume.rows, complete_evaluations(resume.rows), config)
    comparisons = []
    peer = f"v2-{states[1]['seed']}"
    peer_snapshot = state_bytes(states[1]["actor"])
    frozen = {key: load_snapshot(snap) for key, snap in snapshots.items()}
    for trial in range(args.repeats):
        # Same immutable weights/Adam for each backend. Keep the scenario stream
        # advancing across repeats so the cells are independently matched.
        scenario = runner.rng.getstate(), runner.ordinal
        runner.restore(deepcopy(saved))
        if trial:
            runner.rng.setstate(scenario[0])
            runner.ordinal = scenario[1]
        profile = defaultdict(float)
        jobs = runner.jobs(config["fights"], peer, tuple(resume.archive))
        opponents = {"self": None, peer: peer_snapshot}
        labels = {job.rival for job in jobs}
        opponents.update({name: resume.archive[name].read_bytes() for name in labels & resume.archive.keys()})
        start = perf_counter()
        if backend == "native":
            bouts = collect_native(args.library, runner.actor, jobs, frozen=frozen, opponents=opponents,
                                   width=args.width, profile=profile)
        else:
            bouts = collect(pool, state_bytes(runner.actor.state_dict()), jobs, opponents=opponents, training=True,
                            width=config["width"])
        collection = perf_counter() - start
        start = perf_counter()
        audit = update(runner.actor, runner.opt, runner.critic, runner.critic_opt,
                       [bout for bout in bouts if bout.trajectory], None, seed=runner.seed + runner.updates)
        optimization = perf_counter() - start
        ticks = sum(b.row["ticks"] for b in bouts)
        outcomes = [(b.row["ticks"], b.row["win"], b.row["timeouts"]) for b in bouts]
        params = {f"{model}.{name}": value.detach().clone()
                  for model, net in (("actor", runner.actor), ("critic", runner.critic))
                  for name, value in net.state_dict().items()}
        comparisons.append((outcomes, params))
        print(json.dumps(dict(backend=backend, repeat=trial, width=args.width if backend == "native" else config["width"],
                              workers=0 if backend == "native" else config["workers"], ticks=ticks,
                              outcomes=outcomes,
                              collection_s=collection, ppo_s=optimization, profile=profile,
                              ticks_per_s=ticks/(collection+optimization), rss_mib=peak_mib(), ppo=audit)), flush=True)
    return comparisons


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("library", type=Path)
    parser.add_argument("--width", type=int, default=96)
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    if min(args.width, args.repeats) <= 0:
        parser.error("width and repeats must be positive")
    torch.set_num_threads(1)
    resume = read_resume(args.source)
    spec = CombatSpec.from_manifest(resume.states[0]["schema"])
    snapshots = references()
    with ProcessPoolExecutor(resume.config["workers"], mp_context=get_context("spawn"),
                             initializer=initialize, initargs=(spec, snapshots)) as pool:
        # The first Python call includes pool warm-up. Label it rather than discarding it silently.
        python = benchmark(args, "python", resume, spec, snapshots, pool)
        native = benchmark(args, "native", resume, spec, snapshots, None)
    for trial, ((expected, left), (actual, right)) in enumerate(zip(python, native, strict=True)):
        error = {model: max((left[k]-right[k]).abs().max().item() for k in left if k.startswith(model))
                 for model in ("actor", "critic")}
        print(json.dumps(dict(backend="comparison", repeat=trial, parameter_max_abs=error,
                              outcomes_match=expected == actual)), flush=True)
        if expected != actual or max(error.values()) > 5e-6:
            raise RuntimeError(f"Production PPO parity failed on repetition {trial}")


if __name__ == "__main__":
    main()
