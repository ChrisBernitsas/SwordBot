"""Bounded end-to-end resident PPO, complete-fight and Apple MPS microbenchmarks."""

import argparse
from collections import defaultdict
from dataclasses import replace
import os
import json
from pathlib import Path
from time import perf_counter, process_time

import torch

from learning.bedwars_rollout import load_snapshot
from learning.league_sequence_ppo import update, update_fragment
from learning.native_pool import FragmentCollector, infer
from learning.native_pool_league import ActiveArchive, PoolLeague
from learning.native_ppo_benchmark import peak_mib
from learning.nextgen_pilot import references, state_bytes
from learning.sustained_resume import read_resume
from learning.sustained_v2 import Lineage, collect_native
from physics.combat_rules import VANILLA


def run(args):
    resume = read_resume(args.source)
    cut = torch.load(args.resident_bundle,weights_only=True,map_location="cpu") if args.resident_bundle else None
    lineages = cut["lineages"] if cut else resume.states[:2]
    initial, peer = lineages[args.lineage], lineages[1-args.lineage]
    archives = {k:Path(v) for k,v in cut["published"].items()} if cut else {}
    from learning.native_pool_league import hydrate_weights

    checkpoint = hydrate_weights(initial,None)
    spec = checkpoint.spec
    if args.backend == "inference":
        compare_inference(checkpoint, args.width, args.repeats)
        return
    frozen = {label: load_snapshot(data) for label, data in references().items()}
    learner = Lineage(initial["seed"], spec, initial["critic"], 1, 1, 1)
    from learning.terrain_actor import attach_multiscale, attach_terrain
    from physics.terrain_observation import MULTISCALE_SCHEMA

    terrain = initial.get("terrain")
    if terrain:
        attach_terrain(learner, terrain["radius"])
        if terrain["schema"] == MULTISCALE_SCHEMA:
            attach_multiscale(learner)
    learner.restore(initial)
    opponent = hydrate_weights(peer,spec)
    configure = None
    if args.curriculum_stage is not None:
        from learning.bedwars_terrain_curriculum import TerrainCurriculum
        if not terrain:
            attach_terrain(learner,args.terrain_radius)
        configure = TerrainCurriculum(args.curriculum_stage, enchants=args.enchanted_kits,
                                      p4_script_weight=args.p4_script_weight, elongated=args.elongated)
    if args.multiscale_terrain and learner.actor.multiscale is None:
        attach_multiscale(learner)
    if args.backend == "parity":
        check_shards(args,resume,learner,opponent,frozen)
        return
    profile = defaultdict(float)
    opponents = ActiveArchive({**resume.archive, **archives}, spec, 40819)
    selected = opponents.rotate()
    rules = replace(VANILLA,synchronize_blocking=args.synchronize_blocking,
                    unbreakable_equipment=args.unbreakable_equipment)
    schedule = PoolLeague(learner.actor, frozen, opponents, width=args.width, seed=409141, peer=opponent,
                          world_for=bridge_world if args.world == "bridge" else None, mixed=args.league_mix,
                          configure=configure,combat_rules=rules,cps_profile=args.cps_profile)
    pool = (FragmentCollector(args.library, learner.actor, args.width, schedule, profile=profile, fast_sample=not args.torch_sampling, native_history=not args.python_history,
                              batch_multinomial=not args.scalar_multinomial)
            if args.backend == "pool" else None)
    sharded = None
    if args.backend == "shards":
        from learning.native_shards import ShardedCollector

        started = perf_counter()
        sharded = ShardedCollector(args.source,args.library,learner.actor,args.width,args.length,args.workers,
                                   native_history=not args.python_history, worker_threads=args.worker_threads,
                                   direct=not args.copy_output, batch_multinomial=not args.scalar_multinomial,
                                   mixed=args.league_mix, peer=opponent if args.resident_bundle else None,
                                   configure=configure, initial_archives=archives, combat_rules=rules,
                                   cps_profile=args.cps_profile, lineage=args.lineage)
        profile["initialization_s"] = perf_counter()-started
    first_setup = profile.get("initialization_s", 0.)
    profile.clear()
    try:
        for step in range(args.repeats):
            if step:
                profile.clear()
            if step and step % 2 == 0:
                selected = opponents.rotate()
            begin = perf_counter()
            if pool or sharded:
                data = (pool.collect(args.length) if pool else sharded.collect(
                    rotate=bool(step and step%2==0), peer=opponent if args.resident_bundle else None))
                if sharded:
                    profile.update(sharded.profile)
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
            cpu = process_time()
            audit = []
            if pool or sharded:
                fit = update_fragment(learner.actor, learner.opt, learner.critic, learner.critic_opt, data,
                                      seed=initial["seed"] + step, optimizer_audit=audit, profile=profile,
                                      reuse_log_probs=not args.separate_entropy)
            else:
                fit = update(learner.actor, learner.opt, learner.critic, learner.critic_opt,
                             [b for b in data if b.trajectory], None, seed=initial["seed"] + step,
                             optimizer_audit=audit, profile=profile)
            ppo = perf_counter() - begin
            profile["learner_cpu_s"] = process_time() - cpu
            print(json.dumps(dict(backend=args.backend, repeat=step, width=args.width, threads=args.threads,
                                  world=args.world, curriculum_stage=args.curriculum_stage, workers=args.workers if sharded else 1,
                                  ticks=ticks, completed=len(completed), collection_s=collection, ppo_s=ppo,
                                  ticks_per_s=ticks/(collection+ppo),
                                  decisions_per_s=(args.width*args.length)/(collection+ppo) if pool or sharded else None,
                                  profile=profile, rss_mib=peak_mib(),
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
        if sharded:
            sharded.close()


def bridge_world(job):
    from physics.terrain import bridge_arena

    distance = {"close":3., "approach":8., "long":13.}[job.band]
    world = bridge_arena(width=(1,2,3)[job.seed%3],length=8,room=6)
    return world, ((.5,4.,4.-distance/2),(.5,4.,4.+distance/2))


def check_shards(args, resume, learner, peer, frozen):
    from copy import deepcopy

    from learning.native_shards import ShardedCollector, TENSORS

    other = deepcopy(learner)
    archive = ActiveArchive(resume.archive, learner.actor.spec, 40819)
    archive.rotate()
    schedule = PoolLeague(learner.actor, frozen, archive, width=args.width, seed=409141, peer=peer)
    with FragmentCollector(args.library, learner.actor, args.width, schedule,
                           native_history=not args.python_history,
                           batch_multinomial=not args.scalar_multinomial) as single, ShardedCollector(
        args.source,args.library,other.actor,args.width,args.length,args.workers,
        native_history=not args.python_history, worker_threads=args.worker_threads,
        direct=not args.copy_output, batch_multinomial=not args.scalar_multinomial) as parallel:
        for iteration in range(args.repeats):
            rotate = bool(iteration and iteration%2==0)
            if rotate:
                archive.rotate()
            a,b = single.collect(args.length),parallel.collect(rotate=rotate)
            assert a.ticks == b.ticks
            assert sorted(a.completed,key=lambda r:r["seed"]) == sorted(b.completed,key=lambda r:r["seed"])
            for name in TENSORS:
                tol = 5e-6 if name == "log_probs" else 0.
                torch.testing.assert_close(getattr(a,name),getattr(b,name),rtol=0.,atol=tol)
            for policy,batch in ((learner,a),(other,b)):
                update_fragment(policy.actor,policy.opt,policy.critic,policy.critic_opt,batch,
                                seed=8748+iteration,reuse_log_probs=not args.separate_entropy)
            for name in ("actor","critic","opt","critic_opt"):
                torch.testing.assert_close(getattr(learner,name).state_dict(),getattr(other,name).state_dict(),
                                           rtol=1e-5,atol=2e-6)
            print(json.dumps(dict(iteration=iteration+1,workers=args.workers,ticks=a.ticks,
                                  completed=len(a.completed), decisions=a.choices.shape[0]*a.choices.shape[1],
                                  max_joint_logp_error=(a.log_probs-b.log_probs).abs().max().item())),flush=True)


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
    p.add_argument("--backend", choices=("complete", "pool", "shards", "inference", "parity"), required=True)
    p.add_argument("--width", type=int, default=128)
    p.add_argument("--length", type=int, default=96)
    p.add_argument("--fights", type=int, default=96)
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--threads", type=int, default=1)
    p.add_argument("--torch-sampling", action="store_true")
    p.add_argument("--python-history", action="store_true")
    p.add_argument("--separate-entropy", action="store_true")
    p.add_argument("--workers", type=int, default=2)
    p.add_argument("--worker-threads", type=int, default=1)
    p.add_argument("--copy-output", action="store_true")
    p.add_argument("--scalar-multinomial", action="store_true")
    p.add_argument("--league-mix", action="store_true")
    p.add_argument("--world", choices=("flat","bridge"), default="flat")
    p.add_argument("--artifact-root",type=Path,help="directory containing shared local frozen references")
    p.add_argument("--resident-bundle",type=Path,help="use the actor, critic and optimizer state from a resident cut")
    p.add_argument("--curriculum-stage",type=int,choices=range(4))
    p.add_argument("--multiscale-terrain",action="store_true")
    p.add_argument("--elongated",action="store_true")
    p.add_argument("--cps-profile",choices=("legacy","wide"))
    p.add_argument("--lineage",type=int,choices=(0,1),default=0)
    p.add_argument("--unbreakable-equipment",action="store_true")
    p.add_argument("--synchronize-blocking",action="store_true")
    p.add_argument("--enchanted-kits",action="store_true")
    p.add_argument("--p4-script-weight",type=int,default=1)
    p.add_argument("--terrain-radius",type=int,default=1)
    args = p.parse_args()
    if min(args.width, args.length, args.fights, args.repeats, args.threads, args.worker_threads) < 1:
        p.error("expected positive benchmark bounds")
    if args.world != "flat" and args.backend != "pool":
        p.error("terrain benchmarking requires the single-process resident pool")
    if args.curriculum_stage is not None and (args.backend not in ("pool","shards") or args.world != "flat"):
        p.error("curriculum stage requires the resident pool or shards and its own layout selection")
    if args.p4_script_weight < 1 or (args.enchanted_kits or args.p4_script_weight != 1) and args.curriculum_stage is None:
        p.error("kit and P4 overrides require a terrain curriculum and a positive weight")
    if (args.unbreakable_equipment or args.synchronize_blocking) and args.backend not in ("pool","shards"):
        p.error("equipment-rule benchmarking requires the resident collector")
    if (args.multiscale_terrain or args.elongated) and args.curriculum_stage is None:
        p.error("multiscale and elongated benchmarks require a terrain curriculum")
    if args.resident_bundle and args.backend == "parity":
        p.error("the legacy parity mode uses the source bundle")
    if args.artifact_root:
        args.source,args.library = args.source.resolve(),args.library.resolve()
        if args.resident_bundle:
            args.resident_bundle = args.resident_bundle.resolve()
        os.chdir(args.artifact_root)
    torch.set_num_threads(args.threads)
    run(args)


if __name__ == "__main__":
    main()
