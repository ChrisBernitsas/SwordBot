"""Bounded end-to-end resident PPO, complete-fight and Apple MPS microbenchmarks."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
from time import perf_counter

import torch

from learning.bedwars_rollout import load_snapshot
from learning.league_sequence_ppo import update, update_fragment
from learning.native_pool import FragmentCollector, infer
from learning.native_pool_league import ActiveArchive, PoolLeague, load_actor
from learning.native_ppo_benchmark import peak_mib
from learning.nextgen_pilot import references, state_bytes
from learning.sustained_resume import read_resume
from learning.sustained_v2 import Lineage, collect_native


def run(args):
    resume = read_resume(args.source)
    initial, peer = resume.states[:2]
    _, checkpoint = load_actor(args.source / f'v2-{initial["seed"]}-{initial["ticks"]:09d}.pt', None)
    spec = checkpoint.spec
    if args.backend == "inference":
        compare_inference(checkpoint, args.width, args.repeats)
        return
    frozen = {label: load_snapshot(data) for label, data in references().items()}
    learner = Lineage(initial["seed"], spec, initial["critic"], 1, 1, 1)
    learner.restore(initial)
    _, opponent = load_actor(args.source / f'v2-{peer["seed"]}-{peer["ticks"]:09d}.pt', spec)
    profile = defaultdict(float)
    opponents = ActiveArchive(resume.archive, spec, 40819)
    selected = opponents.rotate()
    schedule = PoolLeague(learner.actor, frozen, opponents, width=args.width, seed=409141, peer=opponent)
    pool = (FragmentCollector(args.library, learner.actor, args.width, schedule, profile=profile, fast_sample=not args.torch_sampling)
            if args.backend == "pool" else None)
    first_setup = profile.get("initialization_s", 0.)
    profile.clear()
    try:
        for step in range(args.repeats):
            if step:
                profile.clear()
            if step and step % 2 == 0:
                selected = opponents.rotate()
            begin = perf_counter()
            if pool:
                data = pool.collect(args.length)
                ticks, completed = data.ticks, data.completed
            else:
                jobs = learner.jobs(args.fights, "peer", selected)
                labels = {job.rival for job in jobs}
                states = {"self": None, "peer": state_bytes(opponent.state_dict())}
                states.update({label: resume.archive[label].read_bytes() for label in selected if label in labels})
                data = collect_native(args.library, learner.actor, jobs, frozen=frozen, opponents=states,
                                      width=args.width, profile=profile)
                ticks, completed = sum(b.row["ticks"] for b in data), [b.row for b in data]
            collection = perf_counter() - begin
            begin = perf_counter()
            audit = []
            if pool:
                fit = update_fragment(learner.actor, learner.opt, learner.critic, learner.critic_opt, data,
                                      seed=initial["seed"] + step, optimizer_audit=audit, profile=profile)
            else:
                fit = update(learner.actor, learner.opt, learner.critic, learner.critic_opt,
                             [b for b in data if b.trajectory], None, seed=initial["seed"] + step,
                             optimizer_audit=audit, profile=profile)
            ppo = perf_counter() - begin
            print(json.dumps(dict(backend=args.backend, repeat=step, width=args.width, threads=args.threads,
                                  ticks=ticks, completed=len(completed), collection_s=collection, ppo_s=ppo,
                                  ticks_per_s=ticks/(collection+ppo), profile=profile, rss_mib=peak_mib(),
                                  cache_loads=opponents.loads, active_archives=len(selected),
                                  cold_pool_setup_s=first_setup if not step else None,
                                  wins=sum(b["win"] for b in completed),
                                  timeouts=sum(b["timeouts"] for b in completed),
                                  gradient_norm=sum(a[0] for a in audit)/len(audit),
                                  clip_fraction=sum(a[2] for a in audit)/sum(a[4] for a in audit), **fit)),
                  flush=True)
    finally:
        if pool:
            pool.close()


@torch.no_grad()
def compare_inference(actor, width, repeats):
    from copy import deepcopy
    from physics.native_event_wave import LEGACY_WIDTH

    rng = torch.Generator().manual_seed(9141)
    values = torch.randn((width, LEGACY_WIDTH + actor.spec.features + actor.spec.sizes[6]), generator=rng)
    values[:, -actor.spec.sizes[6]:] = 1.
    values[1::2, -2:] = 0.
    draws = torch.rand((width, len(actor.spec.sizes)), generator=rng, dtype=torch.float64)
    use = torch.ones(width, dtype=torch.bool)
    reference, lp = infer(actor, values, draws, "cpu", use)
    devices = ("cpu", "mps") if torch.backends.mps.is_available() else ("cpu",)
    for device in devices:
        model = deepcopy(actor).to(device)
        x = values.to(device)
        sync = torch.mps.synchronize if device == "mps" else lambda: None
        for _ in range(3):
            actual, actual_lp = infer(model, values, draws, device, use)
        sync()
        begin = perf_counter()
        for _ in range(repeats):
            model.given(x, None)
        sync()
        forward = (perf_counter() - begin) / repeats
        begin = perf_counter()
        for _ in range(repeats):
            infer(model, values, draws, device, use)
        sync()
        full = (perf_counter() - begin) / repeats
        print(json.dumps(dict(backend="inference", device=device, width=width, repeats=repeats,
                              threads=torch.get_num_threads(), forward_ms=forward*1000, inference_ms=full*1000,
                              picks_match=bool(torch.equal(reference, actual)),
                              logp_max_error=(lp - actual_lp).abs().max().item(), rss_mib=peak_mib())), flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("--library", type=Path, default=Path("out/wave-pool.so"))
    p.add_argument("--backend", choices=("complete", "pool", "inference"), required=True)
    p.add_argument("--width", type=int, default=128)
    p.add_argument("--length", type=int, default=96)
    p.add_argument("--fights", type=int, default=96)
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--threads", type=int, default=1)
    p.add_argument("--torch-sampling", action="store_true")
    args = p.parse_args()
    if min(args.width, args.length, args.fights, args.repeats, args.threads) < 1:
        p.error("expected positive benchmark bounds")
    torch.set_num_threads(args.threads)
    run(args)


if __name__ == "__main__":
    main()
