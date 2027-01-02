"""Independent working gates for the elongated-terrain resident league."""

from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from itertools import product
import json
from multiprocessing import get_context
from pathlib import Path

import torch

from learning import combat_stage0_review as baseline
from learning.combat_stage1_review import CAPS, RIVALS, edge
from learning.pursuit_task import STYLES
from learning.sustained_pursuit_audit import play as play_pursuit
from learning.terrain_edge_comparison import cps_fight
from learning.terrain_overnight import _results, recovery_check, retention_check
from learning.terrain_pilot_report import duel_metrics

SEED = 217_663_000
PAIRS = 12
INTERVAL = 768
PATIENCE = 4
BASE_COURSES = ("flat", "platform", "elongated", "edge", "wide-bridge")


@dataclass
class Progress:
    stage: int = 1
    active: bool = True
    streak: int = 0
    stale: int = 0
    best_quality: float | None = None

    def update(self, row, *, pilot=False):
        if pilot and not row["continue"]:
            self.active = False
            return "pilot-gate-failed"
        if self.best_quality is None or row["quality"] >= self.best_quality + .01:
            self.best_quality = row["quality"]
            self.stale = 0
        else:
            self.stale += 1
        self.streak = self.streak + 1 if row["advance"] else 0
        if self.streak >= 2 and self.stage < 3:
            self.stage += 1
            self.streak = self.stale = 0
            self.best_quality = None
            return "advance"
        if self.stale >= PATIENCE:
            self.active = False
            return "stagnation"
        return "hold" if row["continue"] else "below-working-gate"


def chase(task):
    label, mode, cap, seed, side, style = task
    baseline.set_cap(baseline.ACTORS[label],cap)
    job = (seed,side,style,(45,75)[seed%2],(75,150)[seed%4==0])
    return dict(play_pursuit((label,mode,job)),cap=cap,seed=seed,side=side)


def collect_metrics(label, duels, impulses, pursuits):
    def bouts(course):
        return [r for r in duels if r["label"] == label and r["course"] == course]

    flat = bouts("flat")
    reports = {c: duel_metrics(bouts(c)) for c in dict.fromkeys(r["course"] for r in duels if r["label"] == label)}
    pursuit_rows = [r for r in pursuits if r["label"] == label]
    reached = [r["reach_tick"] for r in pursuit_rows if r["reach_tick"] is not None]
    reports["pursuit"] = dict(n=len(pursuit_rows), reach=len(reached), rate=len(reached)/len(pursuit_rows),
                              mean_reach_ticks=sum(reached)/len(reached) if reached else None)
    reports["single"] = recovery_check(impulses,label,False)
    reports["repeated"] = recovery_check(impulses,label,True)
    reports["bridge_30"] = duel_metrics([r for r in bouts("wide-bridge") if r["cap"] == 30])
    reports["flat_by_cap"] = {cap:duel_metrics([r for r in flat if r["cap"] == cap]) for cap in CAPS}
    return reports


def assess(candidate, original, retention, stage):
    def void_rate(name):
        stats = candidate[name]
        return stats["own_void_no_recent_melee"]/stats["bouts"]

    def safe(name, ceiling, minimum_score):
        return void_rate(name) <= ceiling and candidate[name]["score"] >= minimum_score

    edge_stats = candidate["edge"]
    repeat_n = edge_stats["repeat_pressure"]
    repeat_rate = edge_stats["survived_repeat"]/max(1, repeat_n)
    base_edge = original["edge"]
    old_melee = base_edge["survived_repeat"]/max(1, base_edge["repeat_pressure"])
    criteria = dict(
        flat_retention=retention["passes"],
        high_cps=retention["caps"][30] >= -.05,
        high_cps_bridge=safe("bridge_30",.10,original["bridge_30"]["score"]-.075),
        positioning=all(safe(c,.10,original[c]["score"]-.075) for c in ("platform","elongated","wide-bridge")),
        pursuit=candidate["pursuit"]["rate"] >= original["pursuit"]["rate"]-.08,
        efficiency=candidate["flat"]["damage_per_click"] >= original["flat"]["damage_per_click"]*.90,
        contested_score=edge_stats["score"] >= base_edge["score"]-.075,
        repeated_probe=candidate["repeated"]["passes"],
        repeated_melee=repeat_n >= 24 and repeat_rate >= .65,
        single_probe=candidate["single"]["passes"],
    )
    if stage >= 2:
        criteria["ledge"] = safe("wide-ledge",.10,.45)
    if stage >= 3:
        criteria["narrow"] = safe("narrow",.15,.45)
    gains = dict(
        positioning=(sum(candidate[c]["score"]-original[c]["score"] for c in ("platform","elongated","wide-bridge"))/3 >= .02
                     or sum(void_rate(c) for c in ("platform","elongated","wide-bridge"))/3 <=
                     sum(original[c]["own_void_no_recent_melee"]/original[c]["bouts"]
                         for c in ("platform","elongated","wide-bridge"))/3-.02),
        pursuit=candidate["pursuit"]["rate"] >= original["pursuit"]["rate"]+.03,
        efficiency=candidate["flat"]["damage_per_click"] >= original["flat"]["damage_per_click"]*1.05,
        recovery=(repeat_n >= 24 and base_edge["repeat_pressure"] >= 24 and repeat_rate >= old_melee+.05
                  or candidate["repeated"]["n"] >= 24 and
                  candidate["repeated"]["rate"] >= original["repeated"]["rate"]+.05),
        combat=retention["low_delta"] >= .03 or retention["caps"][30] >= .03)
    guardrails = ("flat_retention","high_cps","positioning","pursuit","efficiency","contested_score")
    advance = all(criteria.values())
    continuation = all(criteria[k] for k in guardrails) and (advance or any(gains.values()))
    quality = (candidate["flat"]["score"] + candidate["pursuit"]["rate"] +
               candidate["repeated"]["rate"] + repeat_rate +
               sum(candidate[c]["score"]-void_rate(c) for c in ("platform","elongated","edge","wide-bridge"))/4 +
               sum(candidate[c]["score"]-void_rate(c) for c in ("wide-ledge","narrow") if c in candidate))
    return {"continue":continuation, "advance":advance, "criteria":criteria, "gains":gains, "quality":quality,
            "retention":retention, "repeated_melee_rate":repeat_rate, "metrics":candidate}


class Reviews:
    def __init__(self, out, artifact_root, rules, workers):
        self.out, self.root, self.rules, self.workers = out, Path(artifact_root), rules, workers
        self.rivals = {k:str(self.root/"out/resident-league-review-models"/f"{k}.pt") for k in ("A223","B223")}
        for p in self.rivals.values():
            if not Path(p).is_file():
                raise ValueError(f"missing working review actor {p}")
        self.best = {}

    def run(self, states, iteration, checkpoint, stopping, base):
        directory = self.out/"gates"/f"round-{iteration:05d}"
        directory.mkdir(parents=True)
        models = dict(self.rivals)
        bundle = torch.load(checkpoint,map_location="cpu",weights_only=True)
        courses = {}
        for label, state, weights in zip("AB",states,bundle["lineages"],strict=True):
            if not state.active:
                continue
            path = directory/f"{label}.pt"
            torch.save({k:weights[k] for k in ("actor","schema","terrain")},path)
            models[label] = str(path)
            courses[label] = BASE_COURSES + (("wide-ledge",) if state.stage >= 2 else ()) + (
                ("narrow",) if state.stage >= 3 else ())
        duels = [(label,rival,course,(cap,cap),start,6,SEED)
                 for label, layouts in courses.items()
                 for rival,course,cap,start in product(RIVALS,layouts,CAPS,range(0,PAIRS,6))
                 if course == "flat" or cap == 12 or (course == "wide-bridge" and cap == 30)]
        impulses = [(label,i,side,SEED+1000,True,repeat)
                    for label,i,side,repeat in product((*courses,"idle","inward") if iteration == 0 else courses,
                                                      range(72),(0,1),(False,True))]
        pursuits = [(label,"sampled",cap,SEED+2000+i,side,style)
                    for label,cap,i,side,style in product(courses,(6,30),range(6),(0,1),STYLES)]
        results = []
        with ProcessPoolExecutor(self.workers,mp_context=get_context("spawn"),initializer=baseline.initialize,
                                 initargs=(models,self.root,self.rules)) as pool:
            for name, tasks, callback, is_batch in (
                    ("duels",duels,cps_fight,True), ("edge",impulses,edge,False), ("pursuit",pursuits,chase,False)):
                rows = []
                with (directory/f"{name}.jsonl").open("x",buffering=1) as stream:
                    for batch in _results(pool,callback,tasks,self.workers,stopping):
                        for row in batch if is_batch else (batch,):
                            print(json.dumps(row),file=stream)
                            rows.append(row)
                if len(rows) != len(tasks)*(12 if is_batch else 1):
                    return None
                results.append(rows)
        duel_rows, edge_rows, pursuit_rows = results
        if iteration == 0:
            return {label:collect_metrics(label,duel_rows,edge_rows,pursuit_rows) for label in courses}
        original = read_jsonl(base/"duels.jsonl")
        controls = [r for r in read_jsonl(base/"edge.jsonl") if r["label"] in ("idle","inward")]
        old_metrics = json.loads((base/"metrics.json").read_text())
        rows = {}
        for label in courses:
            stage = states["AB".index(label)].stage
            candidate = collect_metrics(label,duel_rows,edge_rows+controls,pursuit_rows)
            retention = retention_check(
                [r for r in duel_rows if r["label"] == label and r["course"]=="flat"],
                [r for r in original if r["label"] == label and r["course"]=="flat"])
            row = assess(candidate,old_metrics[label],retention,stage)
            rows[label] = row
            rank = (row["advance"],row["continue"],row["quality"])
            key = f"{label}-stage-{stage}"
            if key not in self.best or rank > tuple(self.best[key]["rank"]):
                self.best[key] = dict(iteration=iteration, checkpoint=str(checkpoint), actor=str(directory/f"{label}.pt"),
                                      rank=rank)
        draft = self.out/"best-development.tmp"
        draft.write_text(json.dumps(self.best,indent=2)+"\n")
        draft.replace(self.out/"best-development.json")
        return rows


def read_jsonl(path):
    with path.open() as stream:
        return [json.loads(line) for line in stream if line.endswith("\n")]
