"""Plan or launch an offline two-lineage flat-ground resident league."""

import argparse
from contextlib import ExitStack
from dataclasses import replace
import json
import os
from pathlib import Path
import signal
from time import monotonic

import torch

from learning.bedwars_rollout import load_snapshot
from learning.combat_space import CombatInput
from learning.cps_training import ANCHORS
from learning.league_sequence_ppo import update_fragment
from learning.native_pool_league import load_actor
from learning.native_shards import ShardedCollector
from learning.nextgen_pilot import evaluation_jobs, references
from learning.nextgen_rollout import play_cohort
from learning.sustained_overnight import AuditGame
from learning.sustained_resume import digest, read_resume
from learning.sustained_v2 import Lineage, atomic_save
from physics.native_event_wave import validate_library

PANEL = ("B-73907","peer","Max","Fixed","Counterstep","ReentryCycle","HumanReentryLive")
EVAL_SEED = 1987142400


def evaluate(learners, references_, out, iteration, pairs, stopping):
    jobs = tuple(evaluation_jobs(PANEL,EVAL_SEED,pairs))
    for i, learner in enumerate(learners):
        for cap in (6,12,30):
            for sampled in (True,False):
                for rival in PANEL:
                    if stopping():
                        return
                    games = [AuditGame(j,learner.actor,references_,sampled=sampled,
                                       other=learners[1-i].actor if rival=="peer" else None)
                             for j in jobs if j.rival==rival]
                    for g in games:
                        for client in g.players.values():
                            client.modern = CombatInput(replace(client.actor.spec,clicks_per_second=cap))
                    rows = [b.row for b in play_cohort(games)]
                    wins = sum(r["win"] for r in rows)
                    timeouts = sum(r["timeouts"] for r in rows)
                    print(json.dumps(dict(lineage="AB"[i], iteration=iteration, cap=cap,
                                          sampled=sampled, rival=rival, wins=wins, timeouts=timeouts,
                                          losses=len(rows)-wins-timeouts, rows=rows)),file=out)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--library",required=True,type=Path)
    p.add_argument("--width",type=int,default=1536)
    p.add_argument("--length",type=int,default=32)
    p.add_argument("--workers",type=int,default=6)
    p.add_argument("--threads",type=int,default=4)
    p.add_argument("--iterations",type=int,default=1221)
    p.add_argument("--seconds",type=int,default=7200)
    p.add_argument("--checkpoint-every",type=int,default=64)
    p.add_argument("--eval-every",type=int,default=192)
    p.add_argument("--eval-pairs",type=int,default=4)
    p.add_argument("--seed",type=int,default=7718441)
    p.add_argument("--execute",action="store_true")
    a = p.parse_args()
    if min(a.width,a.length,a.threads,a.iterations,a.seconds,a.checkpoint_every,a.eval_every,a.eval_pairs) < 1 or (
            a.workers < 2 or a.width % a.workers):
        p.error("positive bounds and a width divisible by at least two workers are required")
    if a.output.exists():
        p.error("use a new output directory")
    torch.set_num_threads(a.threads)
    validate_library(a.library)
    resume = read_resume(a.source)
    weights = [load_actor(a.source/ANCHORS[k],None) for k in "AB"]
    if [state["ticks"] for state in resume.states] != [state["ticks"] for state,_ in weights]:
        p.error("source continuation counters and anchor checkpoints differ")
    manifest = dict(vars(a),source=str(a.source.resolve()),output=str(a.output.resolve()),
                    library=str(a.library.resolve()),library_sha256=digest(a.library),
                    decisions_per_lineage=a.width*a.length*a.iterations,
                    reference={k:digest(a.source/v) for k,v in ANCHORS.items()},
                    independent_eval_seed=EVAL_SEED,mix=[55,20,5,10,10],caps=[50,30,20])
    print(json.dumps(manifest,indent=2),flush=True)
    if not a.execute:
        return
    a.output.mkdir(parents=True)
    (a.output/"pid").write_text(f"{os.getpid()}\n")
    (a.output/"config.json").write_text(json.dumps(manifest,indent=2)+"\n")
    (a.output/"archive").mkdir()
    learners = []
    for state,actor in weights:
        learner = Lineage(state["seed"],actor.spec,state["critic"],1,1,1)
        learner.restore(state)
        learners.append(learner)
    frozen = {k:load_snapshot(v) for k,v in references().items()}
    started = monotonic()
    stop = False

    def request_stop(*_):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM,request_stop)
    signal.signal(signal.SIGINT,request_stop)

    def stopping():
        return stop or (a.output/"STOP").exists() or monotonic()-started >= a.seconds

    def save(iteration):
        path = a.output/"archive"/f"round-{iteration:05}.pt"
        if not path.exists():
            atomic_save(dict(iteration=iteration,lineages=[s.state() for s in learners]),path)
        return path

    with ExitStack() as stack:
        log = stack.enter_context((a.output/"progress.jsonl").open("x",buffering=1))
        evaluations = stack.enter_context((a.output/"evaluation.jsonl").open("x",buffering=1))
        pools = [stack.enter_context(ShardedCollector(a.source,a.library,learner.actor,a.width,a.length,a.workers,
                  lineage=i,seed=a.seed+i,mixed=True,peer=learners[1-i].actor)) for i,learner in enumerate(learners)]
        published = {}
        iteration = 0
        save(iteration)
        evaluate(learners,frozen,evaluations,iteration,a.eval_pairs,stopping)
        while iteration < a.iterations and not stopping():
            # Both rollouts sample from the same generation of the two policies.
            batches = []
            round_start = monotonic()
            for i,pool in enumerate(pools):
                batches.append(pool.collect(peer=learners[1-i].actor,rotate=bool(iteration and iteration%16==0),
                                            archives=published))
            for i,(s,batch) in enumerate(zip(learners,batches,strict=True)):
                result = update_fragment(s.actor,s.opt,s.critic,s.critic_opt,batch,a.seed+iteration*2+i)
                s.updates += 1
                s.ticks += batch.ticks
                print(json.dumps(dict(kind="update",lineage="AB"[i],iteration=iteration+1,
                                      cumulative_decisions=(iteration+1)*a.width*a.length,ticks=s.ticks,sim_ticks=batch.ticks,**result)),file=log)
            iteration += 1
            span = monotonic()-round_start
            for s in learners:
                s.train_seconds += span/2
            print(json.dumps(dict(kind="round",iteration=iteration,seconds=monotonic()-started,
                                  ticks_per_second=sum(b.ticks for b in batches)/span)),file=log)
            if iteration % a.checkpoint_every == 0:
                save(iteration)
                for i,s in enumerate(learners):
                    label = f'league-{"AB"[i]}-{iteration:05}'
                    path = (a.output/"archive"/f"{label}.pt").resolve()
                    atomic_save(s.actor.state_dict(),path)
                    published[label] = path
            if iteration % a.eval_every == 0 and not stopping():
                evaluate(learners,frozen,evaluations,iteration,a.eval_pairs,stopping)
        save(iteration)
        if iteration % a.eval_every and not stopping():
            evaluate(learners,frozen,evaluations,iteration,a.eval_pairs,stopping)
        print(json.dumps(dict(kind="finished",iteration=iteration,matched=iteration==a.iterations,
                              seconds=monotonic()-started)),file=log)


if __name__ == "__main__":
    main()
