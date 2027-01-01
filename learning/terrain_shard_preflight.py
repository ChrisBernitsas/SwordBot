"""Small terrain rollout, optimizer and resume check with a frozen resident cut."""

import argparse
from collections import defaultdict
from copy import deepcopy
from dataclasses import replace
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import torch

from learning.bedwars_rollout import load_snapshot
from learning.bedwars_terrain_curriculum import TerrainCurriculum
from learning.league_sequence_ppo import update_fragment
from learning.native_pool import FragmentCollector
from learning.native_pool_league import ActiveArchive, PoolLeague, hydrate_weights
from learning.native_shards import ShardedCollector, TENSORS
from learning.nextgen_pilot import references
from learning.sustained_resume import read_resume
from learning.sustained_v2 import Lineage
from learning.terrain_actor import attach_terrain, terrain_manifest
from physics.combat_rules import VANILLA


def model_for(state, radius):
    base = hydrate_weights(state,None)
    learner = Lineage(state["seed"],base.spec,state["critic"],1,1,1)
    if "terrain" in state:
        attach_terrain(learner,radius)
    learner.restore(state)
    if "terrain" not in state:
        attach_terrain(learner,radius)
    return learner


def snapshot(learner):
    return terrain_manifest(learner.state(),learner.actor)


def run(source, bundle, library, work, width, length, radius, peer_bundle=None, integrity=False, edge_mix=None):
    torch.set_num_threads(1)
    torch.manual_seed(851967)
    states = torch.load(bundle,weights_only=True,map_location="cpu")["lineages"]
    own, other = states
    if peer_bundle is not None:
        other = torch.load(peer_bundle,weights_only=True,map_location="cpu")["lineages"][1]
    learner = model_for(own,radius)
    peer = model_for(other,radius).actor
    parallel = model_for(own,radius)
    parallel.restore(deepcopy(snapshot(learner)))
    historical = work/"terrain-reference.pt"
    torch.save(snapshot(parallel),historical)
    initial = {"terrain-check":historical}
    frozen = {k:load_snapshot(v) for k,v in references().items()}
    archive = ActiveArchive({**read_resume(source).archive,**initial},learner.actor.spec,40819)
    # Exercise archive hydration itself even if a short seeded batch misses it.
    torch.testing.assert_close(archive.model("terrain-check").state_dict(),learner.actor.state_dict())
    archive.rotate()
    settings = dict(seed=409141,mixed=True,combat_rules=replace(VANILLA,unbreakable_equipment=integrity,synchronize_blocking=integrity),configure=TerrainCurriculum(1 if edge_mix else 3,24,True,edge_mix=edge_mix))
    schedule = PoolLeague(learner.actor,frozen,archive,width=width,peer=peer,**settings)
    profile = defaultdict(float)
    with FragmentCollector(library,learner.actor,width,schedule,profile=profile) as pool, ShardedCollector(
        source,library,parallel.actor,width,length,2,peer=peer,initial_archives=initial,**settings
    ) as shards:
        truncations = 0
        previous = None
        for index in range(2):
            begin = perf_counter()
            one = pool.collect(length)
            single_time = perf_counter()-begin
            begin = perf_counter()
            two = shards.collect(peer=peer)
            collection = perf_counter()-begin
            assert one.ticks == two.ticks
            assert sorted(one.completed,key=lambda r:r["seed"]) == sorted(two.completed,key=lambda r:r["seed"])
            for name in TENSORS:
                torch.testing.assert_close(getattr(one,name),getattr(two,name),rtol=0.,
                                           atol=1e-5 if name=="log_probs" else 0.)
            for expected, actual in zip(sorted(one.truncations,key=lambda r:r[:2]),
                                        sorted(two.truncations,key=lambda r:r[:2]),strict=True):
                torch.testing.assert_close(expected,actual,rtol=0.,atol=0.)
            truncations += len(two.truncations)
            update_fragment(learner.actor,learner.opt,learner.critic,learner.critic_opt,one,seed=8123+index)
            if previous is not None:
                restored = model_for(own,radius)
                restored.restore(torch.load(previous,weights_only=True,map_location="cpu"))
                update_fragment(restored.actor,restored.opt,restored.critic,restored.critic_opt,two,seed=8123+index)
            begin = perf_counter()
            fit = update_fragment(parallel.actor,parallel.opt,parallel.critic,parallel.critic_opt,two,seed=8123+index)
            update_s = perf_counter()-begin
            if previous is not None:
                torch.testing.assert_close(snapshot(restored)["actor"],snapshot(parallel)["actor"],rtol=0.,atol=0.)
                torch.testing.assert_close(restored.opt.state_dict(),parallel.opt.state_dict(),rtol=0.,atol=0.)
                torch.testing.assert_close(restored.critic.state_dict(),parallel.critic.state_dict(),rtol=0.,atol=0.)
                torch.testing.assert_close(restored.critic_opt.state_dict(),parallel.critic_opt.state_dict(),rtol=0.,atol=0.)
            if index == 0:
                previous = work/"resume-check.pt"
                torch.save(snapshot(parallel),previous)
            torch.testing.assert_close(learner.actor.state_dict(),parallel.actor.state_dict(),rtol=1e-5,atol=2e-6)
            torch.testing.assert_close(learner.opt.state_dict(),parallel.opt.state_dict(),rtol=1e-5,atol=2e-6)
            print(json.dumps(dict(index=index+1,ticks=two.ticks,truncations=len(two.truncations),**fit,
                                  single_collection_s=single_time,sharded_collection_s=collection,ppo_s=update_s,
                                  cross_shard_logp_error=(one.log_probs-two.log_probs).abs().max().item(),
                                  profiles=shards.profile)),flush=True)
        if not truncations:
            raise RuntimeError("preflight did not exercise administrative bootstrap")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("source","bundle","library"):
        p.add_argument(name,type=Path)
    p.add_argument("--peer-bundle",type=Path)
    p.add_argument("--edge-mix",choices=("centered","contested"))
    p.add_argument("--integrity-rules", action="store_true")
    p.add_argument("--width",type=int,default=16)
    p.add_argument("--radius",type=int,default=2)
    p.add_argument("--length",type=int,default=36)
    a = p.parse_args()
    if a.width < 4 or a.width % 2 or a.length < 28:
        p.error("use an even width of at least 4 and at least 28 decisions per fragment")
    source,bundle,library = (getattr(a,n).resolve() for n in ("source","bundle","library"))
    peer_bundle = a.peer_bundle.resolve() if a.peer_bundle is not None else None
    os.chdir(source.parent.parent)
    with TemporaryDirectory() as work:
        run(source,bundle,library,Path(work),a.width,a.length,a.radius,peer_bundle,a.integrity_rules,a.edge_mix)


if __name__ == "__main__":
    main()
