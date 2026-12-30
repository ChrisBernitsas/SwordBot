"""Bounded offline parameter search followed by a fresh mirrored evaluation."""

import argparse
from dataclasses import asdict, replace
import json
from multiprocessing import get_context
from pathlib import Path
from random import Random
from statistics import mean

from learning.bedwars_mixed import ARMOR_CROSS, DISTANCE_BANDS, MixedJob, RTT_RANGES
from learning.bedwars_rollout import load_snapshot
from learning.combat_space import CombatInput
from learning.cps_training import ANCHORS
from learning.human_reentry import HumanReentryLive, HumanReentryTimed, TunedSpacer
from learning.native_pool_league import load_actor
from learning.nextgen_pilot import references
from learning.nextgen_rollout import play_cohort
from learning.reentry_specialist import CappedScript, PARAMETER_PRESETS, ReentrySpecialist
from learning.sustained_overnight import AuditGame
from learning.sustained_resume import digest

TUNE_SEED = 1_492_241_000
TEST_SEED = 1_493_381_000
LEGACY = ("Timed", "Live", "Spacer")
LEARNED = ("A162", "B162")
GENERAL = ("Max", "Fixed", "P4", "FourRule", "B-73907")


def initialize(source):
    import torch

    global ACTORS, FROZEN, SPACER
    torch.set_num_threads(1)
    ACTORS = {k+"162": load_actor(source/name,None)[1] for k,name in ANCHORS.items()}
    FROZEN = {k: load_snapshot(v) for k,v in references().items()}
    SPACER = json.loads(Path(__file__).with_name("reentry_tuned.json").read_text())


def arms(count):
    base = PARAMETER_PRESETS["ReentryMixed"]
    result = {name:PARAMETER_PRESETS[key] for name,key in
              (("prior","ReentryMixed"),("run","ReentryRun"),("back","ReentryBack"))}
    rng = Random(60404)
    for i in range(count-3):
        result[f"sample-{i+1:02d}"] = replace(
            base, launch_gap=rng.choice((5.4, 6., 6.6, 7.15)), run_gap=rng.choice((7.6, 8.5, 9.4)),
            back_gap=rng.choice((4.1, 5., 5.9)), back_ticks=rng.choice((6, 13, 21)),
            block_ticks=rng.choice((0, 1, 2, 4)), trade_ticks=rng.choice((3, 6, 11)),
            hurt_limit=rng.choice((1, 4, 7)), sprint_off_ticks=rng.choice((0, 1, 2)),
            exit=rng.choice(("mixed", "run", "back")), exit_jump=rng.choice((False, True)),
            jump_reset=rng.choice((False, True)), lead=rng.choice((0., 4., 7.)),
            yaw_cap=rng.choice((65, 90, 180)))
    return result


def evaluate(task):
    label, params, rival, start, pairs, sampled = task
    actor = ACTORS.get(rival)
    tuning = start == TUNE_SEED
    games = []
    for i in range(pairs):
        cap = (12,30)[i%2] if tuning else (6,12,30)[i%3]
        armor = ARMOR_CROSS[(i+int(sampled))%len(ARMOR_CROSS)]
        latency = RTT_RANGES[(i+i//3)%len(RTT_RANGES)]
        band = tuple(DISTANCE_BANDS)[(i+i//4)%len(DISTANCE_BANDS)]
        seed = start+i
        for slot in (0,1):
            job = MixedJob(seed, slot, rival, "specialist", band, armor, latency,
                           (20,55,95)[i%3], hp=((20.,20.),(20.,20.)), tick_limit=420)
            game = AuditGame(job, ACTORS["A162"], FROZEN, other=actor, sampled=sampled)
            script_seed = game.players[slot].rng.getrandbits(48)
            if params is not None:
                script = ReentrySpecialist(script_seed, params)
            elif label == "Timed":
                script = HumanReentryTimed(script_seed)
            elif label == "Live":
                script = HumanReentryLive(script_seed)
            else:
                script = TunedSpacer(SPACER, script_seed, yaw_cap=90)
            game.primary = game.players[slot] = CappedScript(script,cap)
            if actor is not None:
                game.players[1-slot].modern = CombatInput(replace(actor.spec,clicks_per_second=cap))
            games.append((game,cap))
    bouts = []
    for offset in range(0,len(games),16):
        cohort = games[offset:offset+16]
        for bout, (game, cap) in zip(play_cohort([g for g,_ in cohort]),cohort,strict=True):
            bouts.append(dict(bout.row, cap=cap, script=dict(game.primary.counts)))
    return dict(arm=label, rival=rival, sampled=sampled, split="tune" if tuning else "fresh", bouts=bouts)


def score(rows):
    wins = sum(r["win"] for r in rows)
    timeouts = sum(r["timeouts"] for r in rows)
    margin = mean(r["stats"].get("damage_dealt",0)-r["stats"].get("damage_taken",0) for r in rows)
    return dict(n=len(rows), wins=wins, losses=len(rows)-wins-timeouts, timeouts=timeouts,
                score=(wins+.5*timeouts)/len(rows), damage_margin=margin)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--candidates",type=int,default=12)
    parser.add_argument("--tune-pairs",type=int,default=8)
    parser.add_argument("--test-pairs",type=int,default=12)
    parser.add_argument("--workers",type=int,default=4)
    args = parser.parse_args()
    if not 3 <= args.candidates <= 32 or min(args.tune_pairs,args.test_pairs,args.workers) < 1:
        parser.error("expected 3–32 candidates and positive evaluation bounds")
    args.output.mkdir()
    candidates = arms(args.candidates)
    (args.output/"config.json").write_text(json.dumps(dict(
        hashes={k:digest(args.source/v) for k,v in ANCHORS.items()}, candidates={k:asdict(v) for k,v in candidates.items()},
        tune_seed=TUNE_SEED, test_seed=TEST_SEED, tune_pairs=args.tune_pairs, test_pairs=args.test_pairs),indent=2)+"\n")
    tune = {**candidates, **dict.fromkeys(LEGACY)}
    with get_context("spawn").Pool(args.workers,initialize,(args.source,)) as pool, (
        args.output/"bouts.jsonl").open("x",buffering=1) as out:
        results = {}
        tasks = [(name,params,rival,TUNE_SEED,args.tune_pairs,True)
                 for name,params in tune.items() for rival in LEARNED]
        for result in pool.imap(evaluate,tasks):
            print(json.dumps(result),file=out)
            results.setdefault(result["arm"],[]).extend(result["bouts"])
        ranked = {name:score(rows) for name,rows in results.items()}
        selected = sorted(candidates, key=lambda name:(ranked[name]["score"],ranked[name]["damage_margin"]), reverse=True)[:2]
        print(json.dumps(dict(selected=selected, tuning=ranked)), flush=True)
        tested = {name:tune[name] for name in (*selected,*LEGACY)}
        tasks = [(name,params,rival,TEST_SEED,args.test_pairs,sampled)
                 for name,params in tested.items() for rival in (*LEARNED,*GENERAL)
                 for sampled in ((True,False) if rival in LEARNED else (True,))]
        summary = []
        for result in pool.imap(evaluate,tasks):
            print(json.dumps(result),file=out)
            summary.append(dict(arm=result["arm"], rival=result["rival"], sampled=result["sampled"],
                                **score(result["bouts"])))
    (args.output/"summary.json").write_text(json.dumps(dict(selected=selected,tuning=ranked,fresh=summary),indent=2)+"\n")


if __name__ == "__main__":
    main()
