"""Fixed development gates and bounded stage transitions for resident training."""

from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from itertools import islice, product
import json
from multiprocessing import get_context

import torch

from learning import combat_stage0_review as baseline
from learning.combat_stage1_review import CAPS, RIVALS, edge, fight, score

COURSES = {1: ("platform",), 2: ("platform", "bridge", "ledge"),
           3: ("platform", "bridge", "ledge", "wall", "irregular")}
GATE_SEED = 209_681_000
GATE_PAIRS = 12
PATIENCE = 5


def retention_check(candidate, original):
    def subset(rows, cap=None, rival=None):
        return [r for r in rows if (r["cap"] == cap if cap else r["cap"] < 30)
                and (rival is None or r["rival"] == rival)]

    low = score(subset(candidate)) - score(subset(original))
    caps = {c: score(subset(candidate,c))-score(subset(original,c)) for c in CAPS}
    rivals = {r: score(subset(candidate,rival=r))-score(subset(original,rival=r)) for r in RIVALS}
    passed = low >= -.05 and min(caps.values()) >= -1/12-1e-9 and min(rivals.values()) >= -.25
    outcomes = {c:dict(Counter(r["outcome"] for r in subset(candidate,c))) for c in CAPS}
    return dict(low_delta=low,caps=caps,rivals=rivals,outcomes=outcomes,passes=passed)


def recovery_check(rows, label, repeat):
    eligible = {(r["trial"],r["side"]) for r in rows
                if r["label"] == "idle" and r["repeat"] == repeat and r["void"]}
    eligible &= {(r["trial"],r["side"]) for r in rows
                 if r["label"] == "inward" and r["repeat"] == repeat and r["recovered"]}
    sample = [r for r in rows if r["label"] == label and r["repeat"] == repeat
              and (r["trial"],r["side"]) in eligible]
    n = len(sample)
    recovered = sum(r["recovered"] for r in sample)
    return dict(n=n, recovered=recovered, rate=recovered/n if n else 0.,
                passes=n >= 24 and recovered/n >= .60)


def course_check(candidate, original, course):
    counts = Counter(r["outcome"] for r in candidate)
    own_void = sum(r["stats"].get("own_void",0) for r in candidate)
    no_impulse = sum(r["stats"].get("own_void_no_recent_melee",0) for r in candidate)
    n = len(candidate)
    candidate_score = score(candidate)
    reference_score = score(original) if original else None
    passed = (no_impulse/n <= .05 and candidate_score >= reference_score-1/12-1e-9
              if course == "platform" else no_impulse/n <= .15 and candidate_score >= .45)
    return dict(n=n, outcomes=dict(counts), score=candidate_score, reference=reference_score,
                own_void=own_void, no_recent_impulse_void=no_impulse, passes=n >= 96 and passed)


def assess(duels, impulses, label, reference, stage):
    def select(name, course):
        return [r for r in duels if r["label"] == name and r["course"] == course]

    flat = retention_check(select(label,"flat"),select(reference,"flat"))
    courses = {c:course_check(select(label,c),select(reference,c),c) for c in COURSES[stage]}
    single, repeated = (recovery_check(impulses,label,repeat) for repeat in (False,True))
    passed = flat["passes"] and all(c["passes"] for c in courses.values()) and single["passes"] and repeated["passes"]
    return dict(retention=flat, courses=courses, single=single, repeated=repeated, passes=passed)


@dataclass
class GateState:
    stage: int
    rehearsal: int
    streak: int = 0
    stale: int = 0
    best_count: int = -1
    best_quality: float = float("-inf")

    def update(self, metrics):
        checks = [check for row in metrics.values()
                  for check in (row["retention"], row["single"], row["repeated"], *row["courses"].values())]
        count = sum(check["passes"] for check in checks)
        quality = sum(row["retention"]["low_delta"] + row["repeated"]["rate"]
                      + sum(c["score"] for c in row["courses"].values()) for row in metrics.values())/len(metrics)
        if count > self.best_count or (count == self.best_count and quality >= self.best_quality + .01):
            self.best_count, self.best_quality, self.stale = count, quality, 0
        else:
            self.stale += 1
        passed = all(row["passes"] for row in metrics.values())
        self.streak = self.streak + 1 if passed else 0
        if self.streak >= 2 and self.stage < max(COURSES):
            self.stage += 1
            self.streak, self.stale, self.best_count, self.best_quality = 0, 0, -1, float("-inf")
            return "advance"
        if self.stale >= PATIENCE:
            return "stagnation"
        if not passed and self.rehearsal < 20:
            self.rehearsal += 5
            return "more-rehearsal"
        return "hold"


def _results(pool, callback, tasks, workers, stopping):
    remaining = iter(tasks)
    while not stopping():
        chunk = list(islice(remaining, workers))
        if not chunk:
            return
        yield from pool.map(callback,chunk)


class OvernightReviews:
    def __init__(self, out, refs, rivals, artifact_root, rules, workers):
        self.out = out
        self.refs, self.rivals = refs, rivals
        self.artifact_root, self.rules, self.workers = artifact_root, rules, workers
        self.reference_rows = None
        self.control_rows = None
        self.best = {}

    def run(self, stage, iteration, checkpoint, stopping):
        directory = self.out/"gates"/f"round-{iteration:05d}"
        directory.mkdir(parents=True)
        bundle = torch.load(checkpoint,map_location="cpu",weights_only=True)
        models = dict(self.refs,**self.rivals)
        for name, state in zip("AB",bundle["lineages"],strict=True):
            path = directory/f"{name}.pt"
            torch.save({k:state[k] for k in ("actor","schema","terrain")},path)
            models[name] = str(path)

        courses = COURSES[stage]
        duel_tasks = [(label,rival,course,cap,start,6,GATE_SEED)
                      for rival,course,cap,start in product(RIVALS,("flat",*courses),CAPS,range(0,GATE_PAIRS,6))
                      if course == "flat" or cap == 12
                      for label in ("A","B",*(self.refs if self.reference_rows is None and course in ("flat","platform") else ()))]
        impulses = [(label,i,side,GATE_SEED+1000,True,repeat)
                    for i,side,repeat in product(range(72),(0,1),(False,True))
                    for label in ("A","B",*(("idle","inward") if self.control_rows is None else ()))]
        with ProcessPoolExecutor(self.workers,mp_context=get_context("spawn"),initializer=baseline.initialize,
                                 initargs=(models,self.artifact_root,self.rules)) as pool:
            with (directory/"duels.jsonl").open("x") as stream:
                duel_rows = []
                for rows in _results(pool,fight,duel_tasks,self.workers,stopping):
                    for row in rows:
                        print(json.dumps(row),file=stream)
                    duel_rows.extend(rows)
            with (directory/"edge.jsonl").open("x") as stream:
                edge_rows = []
                for row in _results(pool,edge,impulses,self.workers,stopping):
                    print(json.dumps(row),file=stream)
                    edge_rows.append(row)
        if len(duel_rows) != len(duel_tasks)*12 or len(edge_rows) != len(impulses):
            return None
        if self.reference_rows is None:
            self.reference_rows = [r for r in duel_rows if r["label"] in self.refs]
            self.control_rows = [r for r in edge_rows if r["label"] in ("idle","inward")]
        else:
            duel_rows.extend(self.reference_rows)
            edge_rows.extend(self.control_rows)
        metrics = {label:assess(duel_rows,edge_rows,label,f"{label}-start",stage) for label in "AB"}
        (directory/"metrics.json").write_text(json.dumps(metrics,indent=2)+"\n")
        for label, row in metrics.items():
            # Keep independent records by stage and lineage. Favor eligible
            # checkpoints, then flat retention and contested terrain score.
            scorecard = (row["passes"], row["retention"]["passes"],
                         row["retention"]["low_delta"]+row["courses"]["platform"]["score"],
                         row["repeated"]["rate"])
            key = f"stage-{stage}-{label}"
            if key not in self.best or scorecard > tuple(self.best[key]["scorecard"]):
                self.best[key] = dict(checkpoint=str(checkpoint),iteration=iteration,scorecard=scorecard,metrics=row)
        index = self.out/"best-development.json"
        draft = index.with_suffix(".tmp")
        draft.write_text(json.dumps(self.best,indent=2)+"\n")
        draft.replace(index)
        return metrics
