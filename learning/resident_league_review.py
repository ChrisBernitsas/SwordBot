"""Fresh fixed-opponent and pursuit evaluation for the resident league."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from itertools import product
import json
from multiprocessing import get_context
from pathlib import Path
from random import Random

from learning.bedwars_mixed import ARMOR_CROSS, DISTANCE_BANDS, MixedJob, RTT_RANGES
from learning.cps_training import ANCHORS
from learning.human_reentry import TunedSpacer
from learning.nextgen_rollout import play_cohort
from learning.pursuit_task import STYLES
from learning import sustained_overnight as overnight
from learning import sustained_pursuit_audit as pursuit
from learning import sustained_reentry_forks as forks

SEED = 2_011_260_000
RIVALS = ("A162", "B162", "Max", "Fixed", "HumanReentryLive", "ReentryCycleEarly", "TunedSpacer")
CAPS = (6, 12, 30)


def extract_models(run, anchor_run, output):
    """Create a new directory with normal V2 checkpoints for each finalist."""
    import torch

    run, anchor_run, output = map(Path,(run,anchor_run,output))
    output.mkdir()
    models = {name+"162":str(anchor_run/filename) for name,filename in ANCHORS.items()}
    for lineage,label,iteration in ((0,"A223",1221),(1,"B223",1221),(1,"B219",1152)):
        bundle = torch.load(run/"archive"/f"round-{iteration:05}.pt",weights_only=True,map_location="cpu")
        if bundle["iteration"] != iteration:
            raise ValueError(f"checkpoint iteration mismatch for {label}")
        path = output/f"{label}.pt"
        with path.open("xb") as file:
            torch.save(bundle["lineages"][lineage],file)
        models[label] = str(path)
    (output/"models.json").write_text(json.dumps(models,indent=2)+"\n")


def initialize(models):
    overnight.initialize(models, "")
    forks.initialize(models)


def fight(task):
    label, rival, mode, cap, start, count = task
    actor = overnight.actor_for(label, cap)
    other = overnight.actor_for(rival, 30) if rival in ("A162", "B162") else None
    rows = []
    for offset in range(start,start+count,8):
        games = []
        for i in range(offset,min(offset+8,start+count)):
            seed = SEED+i
            random = Random(seed)
            armor, band = random.choice(ARMOR_CROSS), random.choice(tuple(DISTANCE_BANDS))
            rtt, yaw = RTT_RANGES[i % len(RTT_RANGES)], random.choice((25, 60, 100))
            for side in (0,1):
                job = MixedJob(seed,side,rival,"resident-review",band,armor,rtt,yaw,tick_limit=420)
                game = overnight.AuditGame(replace(job,rival="Passive") if rival=="TunedSpacer" else job,
                                            actor,overnight.sustained_v2.FROZEN,other=other,sampled=mode=="sampled")
                if rival=="TunedSpacer":
                    game.rival = TunedSpacer(overnight.TUNING,seed ^ 9415,yaw_cap=65).act
                    game.job = job
                games.append(game)
        rows.extend(dict(label=label,mode=mode,cap=cap,**b.row) for b in play_cohort(games))
    return rows


def chase(task):
    label, mode, cap, seed, side, style = task
    original = forks.ACTORS.get(label)
    if original is not None:
        forks.ACTORS[label] = overnight.actor_for(label,cap)
    try:
        row = pursuit.play((label,mode,(seed,side,style,(45,75)[seed%2],(75,150)[seed%4==0])))
        return dict(row,cap=cap,seed=seed,side=side)
    finally:
        if original is not None:
            forks.ACTORS[label] = original


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("models",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--pairs",type=int,default=48)
    p.add_argument("--workers",type=int,default=6)
    a = p.parse_args()
    if min(a.pairs,a.workers)<1:
        p.error("use positive evaluation bounds")
    a.output.mkdir()
    models = json.loads(a.models.read_text())
    (a.output/"models.json").write_text(json.dumps(models,indent=2)+"\n")
    modes = ("sampled","greedy")
    # 96 paired-role bouts per cell by default. Every actor sees the same bank.
    tasks = [(l,r,m,c,i,min(16,a.pairs-i))
             for l,r,m,c,i in product(models,RIVALS,modes,CAPS,range(0,a.pairs,16))]
    with ProcessPoolExecutor(a.workers,mp_context=get_context("spawn"),initializer=initialize,
                             initargs=(models,)) as pool:
        chase_bank = tuple(product(range(SEED+20000,SEED+20016),(0,1),(*STYLES,"sprint")))
        with (a.output/"pursuit.jsonl").open("x",buffering=1) as out:
            pursuit_tasks = [(l,m,c,*job)
                             for l,m,c in [("direct","scripted",30),*product(models,modes,(6,30))]
                             for job in chase_bank]
            for row in pool.map(chase,pursuit_tasks,chunksize=12):
                print(json.dumps(row),file=out)
        with (a.output/"duels.jsonl").open("x",buffering=1) as out:
            for rows in pool.map(fight,tasks,chunksize=1):
                for row in rows:
                    print(json.dumps(row),file=out)


if __name__ == "__main__":
    main()
