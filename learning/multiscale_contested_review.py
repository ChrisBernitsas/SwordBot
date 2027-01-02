"""Matched development evaluation of the two bounded terrain curricula."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from itertools import product
import json
from math import floor
from multiprocessing import get_context
from pathlib import Path
from random import Random

import torch

from learning import combat_stage0_review as base
from learning.bedwars_terrain_curriculum import varied_contested_spawns
from learning.elongated_overnight import chase
from learning.combat_stage1_review import edge
from learning.nextgen_rollout import opponent_for
from physics.movement import FlatGround
from learning.knockback_redirect import KnockbackRedirect
from learning.multiscale_review import ExchangeGame
from learning.sustained_resume import digest
from learning.pursuit_task import STYLES
from learning.terrain_edge_comparison import cps_fight

SEED = 239_162_500
COURSES = ("flat", "elongated", "edge", "wide-bridge", "wide-ledge")
RIVALS = ("A-start", "B-start", "Redirect", "Guard", "HumanReentryLive")


def support_query(world):
    def support(x, y, z):
        if isinstance(world, FlatGround):
            return True
        return any(world.solid_cell(floor(x), floor(y)-depth, floor(z)) for depth in (1, 2))
    return support


def diagnostic_probe(task):
    def controller(label, seed, world):
        if label not in ("Redirect", "Guard"):
            return None
        return KnockbackRedirect(opponent_for("P4", seed, {}, True), support_query(world),
                                 redirect=label=="Redirect").act
    return edge(task, controller_factory=controller)


class RecoveryGame(ExchangeGame):
    def __init__(self, job, *args, **kwargs):
        if kwargs.get("outward") is not None:
            rng = Random(job.seed ^ 0x4BE22)
            motion = tuple((rng.choice((-.09, 0., .09, .16)), rng.choice((-.08, 0., .08))) for _ in range(2))
            kwargs["approach_motion"] = motion[::-1] if job.side else motion
        diagnostic = job.rival in ("Redirect", "Guard")
        super().__init__(replace(job, rival="P4") if diagnostic else job, *args, **kwargs)
        if diagnostic:
            support = support_query(self.scheduler.duel._world)
            self.rival = KnockbackRedirect(self.rival, support, redirect=job.rival=="Redirect").act
            self.job = job

    def measure_frame(self, frame):
        super().measure_frame(frame)
        if self.outward is None:
            return
        state = self.scheduler.duel.server[self.player]
        for impulse in self.impulses[-16:]:
            age = self.ticks - impulse["tick"]
            if age > 35:
                continue
            impulse["observed_ticks"] = age
            if state.on_ground and self.margin() >= .35:
                impulse["consecutive_stable"] = impulse.get("consecutive_stable", 0)+1
                if impulse["consecutive_stable"] == 5:
                    impulse.setdefault("stable_return_tick", age)
            else:
                impulse["consecutive_stable"] = 0


def fight(task):
    return cps_fight(task, game_type=RecoveryGame, edge_spawns=varied_contested_spawns)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pilot", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--pairs", type=int, default=8)
    a = p.parse_args()
    if a.pairs < 1 or a.workers < 1:
        p.error("positive pair and worker counts required")
    source, out = a.pilot.resolve(), a.output.resolve()
    cfg = json.loads((source/"control/config.json").read_text())
    out.mkdir()
    models, hashes = {}, {}
    for variant, cut in (("start", 0), ("control", 245), ("contested", 245)):
        source_path = source/("control" if variant == "start" else variant)/"archive"/f"round-{cut:05d}.pt"
        state = torch.load(source_path, weights_only=True, map_location="cpu")
        if state["iteration"] != cut:
            raise ValueError(f"wrong source iteration in {source_path}")
        for label, row in zip("AB",state["lineages"],strict=True):
            name = f"{label}-{variant}"
            path = out/f"{name}.pt"
            torch.save({k:row[k] for k in ("actor", "schema", "terrain", "ticks")}, path)
            models[name], hashes[name] = str(path), digest(source_path)
    jobs = [(label,rival,course,(cap,cap),192+i,min(6,a.pairs-i),SEED)
            for label,rival,course,cap,i in product(models,RIVALS,COURSES,(6,30),range(0,a.pairs,6))
            if label != rival and (rival not in ("Redirect","Guard") or course in ("edge","elongated"))]
    pursuits = [(label,"sampled",cap,SEED+1000+i,seat,style)
                for label,cap,i,seat,style in product(models,(6,30),range(6),(0,1),STYLES)]
    probes = list(product(("Redirect", "Guard", "idle", "inward"), range(192,264), (0,1),
                          (SEED+3000,), (True,), (False,True)))
    (out/"plan.json").write_text(json.dumps(dict(seed=SEED,pairs=a.pairs,models=models,sha256=hashes,
        duel_count=sum(2*r[-2] for r in jobs),pursuit_count=len(pursuits),probe_count=len(probes)),indent=2)+"\n")
    with ProcessPoolExecutor(a.workers,mp_context=get_context("spawn"),initializer=base.initialize,
        initargs=(models,cfg["artifact_root"],cfg["combat_profiles"]["vanilla"])) as pool:
        for name, fn, tasks, is_batch in (("duels",fight,jobs,True),("pursuit",chase,pursuits,False),
                                             ("diagnostic",diagnostic_probe,probes,False)):
            count = 0
            with (out/f"{name}.jsonl").open("x", buffering=1) as stream:
                for result in pool.map(fn,tasks,chunksize=1 if is_batch else 8):
                    for row in result if is_batch else (result,):
                        print(json.dumps(row),file=stream)
                        count += 1
            print(name,count,flush=True)
            if count != (sum(2*r[-2] for r in tasks) if is_batch else len(tasks)):
                raise RuntimeError(f"incomplete {name} panel")


if __name__ == "__main__":
    main()
