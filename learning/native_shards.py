"""Optional persistent rollout workers with one parent PPO learner."""

from collections import defaultdict
from dataclasses import fields
from multiprocessing import get_context
from time import perf_counter, process_time
import traceback

import torch

from learning.bedwars_rollout import load_snapshot
from learning.native_pool import Fragment, FragmentCollector
from learning.native_pool_league import ActiveArchive, PoolLeague, load_actor
from learning.native_ppo_benchmark import peak_mib
from learning.nextgen_pilot import references
from learning.sustained_resume import read_resume
from physics.combat_rules import VANILLA
from physics.native_event_wave import LEGACY_WIDTH
from physics.terrain_observation import MULTISCALE_SCHEMA

TIME_TENSORS = frozenset(("features","critic_inputs","choices","log_probs","rewards","terminal"))
TENSORS = tuple(f.name for f in fields(Fragment) if f.name not in ("ticks","completed","truncations"))


def storage(actor, width, length, workers):
    size = LEGACY_WIDTH + actor.spec.features + actor.spec.sizes[6]
    if hasattr(actor, "terrain_radius"):
        size += actor.voxels
    batch = (width//workers, length)
    forms = ((batch+(size,), torch.float32), (batch+(3,), torch.float32),
             (batch+(len(actor.spec.sizes),),torch.int64), (batch,torch.float32),
             (batch,torch.float32), (batch,torch.bool), ((batch[0],size),torch.float32),
             ((batch[0],3),torch.float32), ((batch[0],),torch.bool))
    return {name:torch.empty((workers,*shape),dtype=dtype).share_memory_()
            for name,(shape,dtype) in zip(TENSORS,forms,strict=True)}


def worker(link, source, library, width, shard, shards, learner_state, buffers, native_history, threads, direct, lineage, seed, mixed, peer_state, batch_multinomial, initial_archives, combat_rules, configure, learner_terrain, peer_terrain, cps_profile):
    try:
        torch.set_num_threads(threads)
        run = read_resume(source)
        own, other = run.states[lineage],run.states[1-lineage]
        _, actor = load_actor(source/f'v2-{own["seed"]}-{own["ticks"]:09d}.pt', None)
        _, peer = load_actor(source/f'v2-{other["seed"]}-{other["ticks"]:09d}.pt', actor.spec)
        from learning.terrain_actor import TerrainActor

        if learner_terrain is not None:
            actor = TerrainActor(actor, learner_terrain["radius"],
                                 multiscale=learner_terrain["schema"] == MULTISCALE_SCHEMA)
        if peer_terrain is not None:
            peer = TerrainActor(peer, peer_terrain["radius"],
                                multiscale=peer_terrain["schema"] == MULTISCALE_SCHEMA)
        frozen = {k:load_snapshot(v) for k,v in references().items()}
        archive = ActiveArchive({**run.archive, **initial_archives}, actor.spec, 40819)
        archive.rotate()
        profile = defaultdict(float)
        schedule = PoolLeague(actor,frozen,archive,width=width,seed=seed,peer=peer,shard=shard,shards=shards,mixed=mixed,combat_rules=combat_rules,configure=configure,cps_profile=cps_profile)
        with FragmentCollector(library,actor,width,schedule,profile=profile,native_history=native_history,
                               batch_multinomial=batch_multinomial) as collector:
            link.send(("ready",profile["initialization_s"]))
            while True:
                message = link.recv()
                if message is None:
                    break
                length, rotate, archives = message
                local = {name: value[:, :length] if name in TIME_TENSORS else value
                         for name, value in buffers.items()}
                archive.files.update(archives)
                if rotate:
                    archive.rotate()
                profile.clear()
                begin = perf_counter()
                actor.load_state_dict(learner_state)
                if peer_state is not None:
                    peer.load_state_dict(peer_state)
                profile["snapshot_s"] = perf_counter()-begin
                cpu = process_time()
                fragment = collector.collect(length, output=local if direct else None)
                profile["worker_cpu_s"] = process_time()-cpu
                begin = perf_counter()
                if not direct:
                    for name, target in local.items():
                        target.copy_(getattr(fragment,name))
                profile["publish_s"] = perf_counter()-begin
                link.send(("data",(fragment.ticks,fragment.completed,dict(profile),peak_mib(),
                                  [(i,t,x.tolist(),v.tolist()) for i,t,x,v in fragment.truncations])))
    except (EOFError, BrokenPipeError):
        pass
    except Exception:
        link.send(("error",traceback.format_exc()))
    finally:
        link.close()


class ShardedCollector:
    """One immutable shared snapshot and indexed output buffers per rollout.

    Workers keep their own inference modules, clocks, RNG and archived opponents.
    The parent does a single PPO update in global arena order.
    """

    def __init__(self, source, library, actor, width, length, workers, *, native_history=True, worker_threads=1, direct=True,
                 lineage=0, seed=409141, mixed=False, peer=None, batch_multinomial=True, initial_archives=None, combat_rules=VANILLA, configure=None, cps_profile=None):
        if workers < 2 or width < workers or width % workers:
            raise ValueError("parallel width must divide evenly across at least two workers")
        self.actor, self.length = actor, length
        self.state = {name:v.detach().clone().share_memory_() for name,v in actor.state_dict().items()}
        self.peer_state = None if peer is None else {k:v.detach().clone().share_memory_()
                                                       for k,v in peer.state_dict().items()}
        self.buffers = storage(actor,width,length,workers)
        self.processes = []
        context = get_context("spawn")
        try:
            for i in range(workers):
                parent, child = context.Pipe()
                local = {name:rows[i] for name,rows in self.buffers.items()}
                process = context.Process(target=worker,args=(child,source,library,width//workers,i,
                                          workers,self.state,local,native_history,worker_threads,direct,
                                          lineage,seed,mixed,self.peer_state,batch_multinomial,initial_archives or {},combat_rules,
                                          configure,
                                          actor.terrain_manifest() if hasattr(actor, "terrain_radius") else None,
                                          peer.terrain_manifest() if hasattr(peer, "terrain_radius") else None,
                                          cps_profile))
                process.start()
                child.close()
                self.processes.append((process,parent))
            self.setup = [self.receive(link,"ready") for _,link in self.processes]
        except BaseException:
            self.close()
            raise

    @staticmethod
    def receive(link, expected):
        if not link.poll(120):
            raise TimeoutError(f"native shard did not send {expected}")
        kind, value = link.recv()
        if kind != expected:
            raise RuntimeError(f"native shard failed while waiting for {expected}\n{value}")
        return value

    def collect(self, *, rotate=False, peer=None, archives=None, length=None):
        length = self.length if length is None else length
        if not 1 <= length <= self.length:
            raise ValueError("requested fragment exceeds allocated rollout storage")
        started = perf_counter()
        for name,v in self.actor.state_dict().items():
            self.state[name].copy_(v)
        if self.peer_state is not None:
            if peer is None:
                raise ValueError("expected an immutable peer snapshot for this rollout")
            for name,value in peer.state_dict().items():
                self.peer_state[name].copy_(value)
        for _,link in self.processes:
            link.send((length,rotate,archives or {}))
        result = [self.receive(link,"data") for _,link in self.processes]
        received = perf_counter()
        data = {name:(rows[:, :, :length] if name in TIME_TENSORS else rows).transpose(0,1).contiguous().flatten(0,1)
                for name,rows in self.buffers.items()}
        ticks = sum(r[0] for r in result)
        completed = [r for shard in result for r in shard[1]]
        self.profile = dict(snapshot_and_barrier_s=received-started, merge_s=perf_counter()-received,
                            worker_peak_rss_mib=[r[3] for r in result], worker=[r[2] for r in result])
        truncations = [(i*len(result)+shard,t,torch.tensor(x),torch.tensor(v))
                       for shard,r in enumerate(result) for i,t,x,v in r[4]]
        return Fragment(**data,ticks=ticks,completed=completed,truncations=truncations)

    def close(self):
        for _,link in self.processes:
            try:
                link.send(None)
            except (BrokenPipeError, OSError):
                pass
            link.close()
        for process,_ in self.processes:
            process.join(5)
            if process.is_alive():
                process.terminate()
                process.join()
        self.processes.clear()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
