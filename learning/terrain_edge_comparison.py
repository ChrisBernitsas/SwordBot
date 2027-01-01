"""Evaluate saved policies at center and contested-edge starts using scheduled melee."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from itertools import product
import json
from multiprocessing import get_context
from pathlib import Path

import torch

from learning import combat_stage0_review as baseline
from learning.bedwars_mixed import MixedJob
from learning.bedwars_terrain_curriculum import contested_spawns, wide_bridge
from learning.combat_stage1_review import PlatformGame, RIVALS, edge, fight, platform
from learning.nextgen_rollout import play_cohort
from learning.overnight_checkpoint_review import scenario_cell
from physics.duel import VelocityUpdate
from physics.scheduler import Stage

SEED = 213_381_000
CUTS = {"A-start": 0, "A-recovery": 2014, "A-best": 6620, "A-final": 9683,
        "B-start": 0, "B-platform": 3523, "B-best": 5062, "B-final": 9683}


class EdgePressureGame(PlatformGame):
    def __init__(self, *args, outward, **kwargs):
        super().__init__(*args,**kwargs)
        self.outward = outward
        self.pressure_hits = []

    def measure_frame(self, frame):
        super().measure_frame(frame)
        if self.outward is None:
            return
        axis, sign = self.outward
        pos = sign*self.pos[0][2*axis]
        for event in frame.packets:
            packet = event.packet
            if (event.stage is Stage.APPLIED and packet.player == self.player
                    and isinstance(packet.payload, VelocityUpdate)):
                strength = sign*packet.payload.wire[2*axis]/8000
                if strength > .02:
                    self.pressure_hits.append([self.ticks,pos,pos,strength])
        for hit in self.pressure_hits:
            if self.ticks-hit[0] <= 10:
                hit[2] = max(hit[2],pos)

    def result(self):
        result = super().result()
        if self.outward is not None:
            hits = self.pressure_hits
            self.stats["outward_impulses"] = len(hits)
            self.stats["repeat_pressure"] = any(0 < b[0]-a[0] <= 20 for a,b in zip(hits,hits[1:]))
            self.stats["outward_received"] = sum(h[3] for h in hits)
            self.stats["peak_out_per_impulse_sum"] = sum(h[2]-h[1] for h in hits)
            result.row["stats"].update({k:self.stats[k] for k in
                ("outward_impulses","repeat_pressure","outward_received","peak_out_per_impulse_sum")})
        return result


def pressure(task):
    label,rival,course,cap,start,count,seed = task
    actor, other = baseline.ACTORS[label], baseline.ACTORS.get(rival)
    baseline.set_cap(actor,cap)
    if other is not None:
        baseline.set_cap(other,cap)
    games = []
    for i in range(start,start+count):
        band, armor, rtt = scenario_cell(i)
        for seat in (0,1):
            if course == "edge":
                world, _, _ = platform(i)
                spawns, axis, sign = contested_spawns(world,i,seat)
                outward = axis,sign
            else:
                world, spawns = wide_bridge(i,room=6)
                if seat:
                    spawns = spawns[::-1]
                outward = None
            job = MixedJob(seed+i,seat,rival,"edge-development",band,armor,rtt,(25,60,100)[i%3],tick_limit=480)
            games.append(EdgePressureGame(job,actor,baseline.FROZEN,other=other,sampled=True,
                                          terrain=world,terrain_spawns=spawns,combat_rules=baseline.RULES,
                                          outward=outward))
    return [dict(label=label,course=course,cap=cap,**bout.row) for bout in play_cohort(games)]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("run",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--cut",action="append",nargs=2,metavar=("LABEL","ITERATION"),
                   help="override the default cuts, with A- or B-prefixed labels")
    p.add_argument("--seed",type=int,default=SEED)
    p.add_argument("--pairs",type=int,default=12)
    p.add_argument("--workers",type=int,default=6)
    p.add_argument("--ablation",action="store_true",
                   help="compare two selected checkpoints with their terrain residual disabled")
    a = p.parse_args()
    if min(a.pairs,a.workers)<1:
        p.error("use positive bounds")
    cuts = {label:int(iteration) for label,iteration in a.cut} if a.cut else CUTS
    if (a.cut and a.ablation) or any(label[0:2] not in ("A-","B-") or "/" in label or cut < 0
                                      for label,cut in cuts.items()):
        p.error("use positive cut numbers and A- or B-prefixed labels without slashes")
    cfg = json.loads((a.run/"config.json").read_text())
    out = a.output.resolve()
    out.mkdir()
    originals = cfg["artifact_root"]
    anchor = Path(originals)/"out/resident-league-review-models"
    models = {r:str(anchor/f"{r}.pt") for r in ("A223","B223")}
    selected = {k:CUTS[k] for k in ("A-final","B-best")} if a.ablation else cuts
    for name, iteration in selected.items():
        state = torch.load(a.run/"archive"/f"round-{iteration:05d}.pt",map_location="cpu",weights_only=True)
        weights = state["lineages"]["AB".index(name[0])]
        path = out/f"{name}.pt"
        torch.save({k:weights[k] for k in ("schema","actor","terrain","ticks")},path)
        models[name] = str(path)
        if a.ablation:
            disabled = {k:v for k,v in weights.items() if k in ("schema","actor","terrain","ticks")}
            disabled["actor"] = dict(disabled["actor"])
            for k in ("residual.2.weight","residual.2.bias"):
                disabled["actor"][k] = torch.zeros_like(disabled["actor"][k])
            path = out/f"{name}-no-voxels.pt"
            torch.save(disabled,path)
            models[path.stem] = str(path)
    labels = tuple(k for k in models if k not in RIVALS)
    (out/"plan.json").write_text(json.dumps(dict(seed=a.seed,models=models,cuts=selected,pairs=a.pairs,ablation=a.ablation),indent=2)+"\n")
    def tasks(courses):
        return ((label,rival,course,cap,i,min(6,a.pairs-i),a.seed)
                for course,label,rival,cap,i in product(courses,labels,RIVALS,(6,12,30),range(0,a.pairs,6))
                if course == "flat" or cap == 12)

    with ProcessPoolExecutor(a.workers,mp_context=get_context("spawn"),initializer=baseline.initialize,
                             initargs=(models,originals,cfg["combat_profiles"]["vanilla"])) as pool:
        with (out/"duels.jsonl").open("x",buffering=1) as f:
            for function,courses in ((fight,("platform",) if a.ablation else ("flat","platform")),(pressure,("edge","wide-bridge"))):
                for rows in pool.map(function,tasks(courses)):
                    for row in rows:
                        print(json.dumps(row),file=f)
        with (out/"edge.jsonl").open("x",buffering=1) as f:
            cases = ((label,i,side,a.seed+1000,True,repeat)
                     for i,side,repeat,label in product(range(72),(0,1),(False,True),(*labels,"inward","idle")))
            for row in pool.map(edge,cases,chunksize=4):
                print(json.dumps(row),file=f)


if __name__ == "__main__":
    main()
