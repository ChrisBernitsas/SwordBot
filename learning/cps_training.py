"""Prepare or execute one arm of the offline V2 cadence comparison."""

import argparse
from collections import defaultdict
from dataclasses import replace
import json
import os
from pathlib import Path
import signal
from time import monotonic

import torch

from learning.bedwars_rollout import load_snapshot
from learning.combat_space import CombatInput
from learning.league_sequence_ppo import update_fragment
from learning.native_pool import FragmentCollector
from learning.native_pool_league import ActiveArchive, PoolLeague, load_actor
from learning.nextgen_pilot import evaluation_jobs, references
from learning.nextgen_report import summary
from learning.nextgen_rollout import play_cohort
from learning.sustained_overnight import AuditGame
from learning.sustained_resume import digest, read_resume
from learning.sustained_v2 import Lineage, atomic_save

ANCHORS = {"A": "v2-164113-162261606.pt", "B": "v2-168307-162254994.pt"}
RIVALS = ("Max", "Fixed", "FourRule", "HumanReentryLive", "B-73907", "peer")
CAPS = (4, 6, 8, 10, 12, 15, 20, 30)
CROSS_SEED = 1_268_441_200  # working bank, independent of any final promotion bank


@torch.no_grad()
def evaluate(actor, peer, frozen, path, label, update, pairs, *, endpoint, stopping=lambda: False):
    caps = CAPS if endpoint else (6, 12, 30)
    bank = tuple(evaluation_jobs(RIVALS, CROSS_SEED, pairs))
    with path.open("a", buffering=1) as out:
        for sampled in (True, False):
            for cap in caps:
                learner = replace(actor.spec, clicks_per_second=cap)
                for rival in RIVALS:
                    if stopping():
                        return
                    bouts = []
                    jobs = [j for j in bank if j.rival == rival]
                    for start in range(0, len(jobs), 16):
                        games = [AuditGame(j, actor, frozen, other=peer if rival == "peer" else None,
                                           sampled=sampled) for j in jobs[start:start+16]]
                        for g in games:
                            g.players[g.player].modern = CombatInput(learner)
                        bouts.extend(play_cohort(games))
                    rows = [b.row for b in bouts]
                    stats = summary(rows)
                    presses = sum(r["stats"].get("taps", 0) for r in rows)
                    accepted = sum(r["stats"].get("accepted", 0) for r in rows)
                    wins, timeouts = (sum(r[key] for r in rows) for key in ("win", "timeouts"))
                    print(json.dumps(dict(lineage=label, update=update, mode="sampled" if sampled else "greedy",
                                          cap=cap, rival=rival, wins=wins, timeouts=timeouts,
                                          losses=len(rows)-wins-timeouts, result=stats, presses=presses,
                                          accepted_per_press=accepted/presses if presses else None,
                                          damage_per_press=stats["damage_dealt"]*len(rows)/presses if presses else None,
                                          rows=rows)), file=out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--library", type=Path, default=Path("out/wave-pool.so"))
    parser.add_argument("--arm", choices=("fixed", "random", "curriculum"), required=True)
    parser.add_argument("--lineage", choices=tuple(ANCHORS), required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--width", type=int, default=128)
    parser.add_argument("--length", type=int, default=96)
    parser.add_argument("--updates", type=int, default=428)
    parser.add_argument("--seconds", type=int, default=7200)
    parser.add_argument("--checkpoint-every", type=int, default=32)
    parser.add_argument("--eval-every", type=int, default=128)
    parser.add_argument("--eval-pairs", type=int, default=8, help="paired seats per rival, inference mode and cap")
    parser.add_argument("--rotate-every", type=int, default=16)
    parser.add_argument("--execute", action="store_true", help="without this flag, only print the checked plan")
    args = parser.parse_args()
    if min(args.width, args.length, args.updates, args.seconds, args.checkpoint_every, args.eval_every,
           args.eval_pairs, args.rotate_every, args.seed) < 1:
        parser.error("expected positive bounds")
    if args.output.exists():
        parser.error("output must be a new directory")
    torch.set_num_threads(1)
    source = read_resume(args.source)
    own_path = args.source / ANCHORS[args.lineage]
    peer_path = args.source / ANCHORS["B" if args.lineage == "A" else "A"]
    state, actor = load_actor(own_path, None)
    _, peer = load_actor(peer_path, actor.spec)
    if state["stage"] != "league" or actor.spec.max_attack_presses != 3 or actor.spec.clicks_per_second != 30:
        parser.error("expected a sustained V2 league checkpoint with the validated three-press envelope")
    from physics.native_event_wave import validate_library
    if not hasattr(validate_library(args.library), "swordbot_wave_ready_pool"):
        parser.error("rebuild the native pool library")
    plan = dict(vars(args), source=str(args.source.resolve()), output=str(args.output.resolve()),
                library=str(args.library.resolve()), train_decisions=args.width*args.length*args.updates,
                initial_actor_sha256=digest(own_path), peer_sha256=digest(peer_path),
                library_sha256=digest(args.library), working_eval_seed=CROSS_SEED,
                archived_pool=len(source.archive), objective="undiscounted terminal-only")
    print(json.dumps(plan, indent=2), flush=True)
    if not args.execute:
        return

    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / "config.json").write_text(json.dumps(plan, indent=2) + "\n")
    (args.output / "pid").write_text(f"{os.getpid()}\n")
    initial = monotonic()
    stop = False

    def request_stop(_signal, _frame):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)

    def stopping():
        return stop or (args.output / "STOP").exists() or monotonic() - initial >= args.seconds

    learner = Lineage(state["seed"], actor.spec, state["critic"], 1, 1, 1)
    learner.restore(state)
    frozen = {name: load_snapshot(raw) for name, raw in references().items()}
    archive = ActiveArchive(source.archive, actor.spec, args.seed ^ 0x638C94)
    archive.rotate()
    schedule = PoolLeague(learner.actor, frozen, archive, width=args.width, seed=args.seed, arm=args.arm, peer=peer)
    eval_path = args.output / "evaluation.jsonl"
    profile = defaultdict(float)
    branch_ticks = updates = 0

    def save():
        atomic_save(dict(**learner.state(), branch_ticks=branch_ticks, branch_updates=updates,
                         branch_seed=args.seed, branch_arm=args.arm), args.output / f"update-{updates:05}.pt")

    save()
    with (args.output / "progress.jsonl").open("x", buffering=1) as log, \
            FragmentCollector(args.library, learner.actor, args.width, schedule, profile=profile) as collector:
        def report(**fields):
            row = dict(updates=updates, ticks=branch_ticks, elapsed_s=monotonic()-initial, **fields)
            print(json.dumps(row), file=log, flush=True)
            print(json.dumps(row), flush=True)

        evaluate(learner.actor, peer, frozen, eval_path, args.lineage, 0, args.eval_pairs, endpoint=True, stopping=stopping)
        while updates < args.updates and not stopping():
            if updates and updates % args.rotate_every == 0:
                archive.rotate()
            profile.clear()
            schedule.fraction = updates / args.updates
            begin = monotonic()
            data = collector.collect(args.length)
            collection = monotonic()-begin
            begin = monotonic()
            result = update_fragment(learner.actor, learner.opt, learner.critic, learner.critic_opt,
                                     data, args.seed + updates, profile=profile)
            ppo = monotonic()-begin
            updates += 1
            branch_ticks += data.ticks
            learner.ticks += data.ticks
            learner.updates += 1
            learner.train_seconds += collection+ppo
            report(kind="update", train_decisions=updates*args.width*args.length, new_ticks=data.ticks,
                   wins=sum(r["win"] for r in data.completed), timeouts=sum(r["timeouts"] for r in data.completed),
                   n=len(data.completed), ticks_per_second=data.ticks/(collection+ppo), profile=profile,
                   archive=archive.active, archive_loads=archive.loads, **result)
            if updates % args.checkpoint_every == 0 or updates % args.eval_every == 0:
                save()
            if updates % args.eval_every == 0 and updates < args.updates and not stopping():
                evaluate(learner.actor, peer, frozen, eval_path, args.lineage, updates, args.eval_pairs, endpoint=False, stopping=stopping)
        save()
        if not stopping():
            evaluate(learner.actor, peer, frozen, eval_path, args.lineage, updates, args.eval_pairs, endpoint=True, stopping=stopping)
        report(kind="finished", reached_matched_budget=updates == args.updates)


if __name__ == "__main__":
    main()
