"""Plan or launch an offline two-lineage flat-ground resident league."""

import argparse
from contextlib import ExitStack
from dataclasses import asdict, replace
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
from learning.native_pool_league import hydrate_weights, load_actor
from learning.native_shards import ShardedCollector
from learning.nextgen_pilot import evaluation_jobs, references
from learning.nextgen_rollout import play_cohort
from learning.bedwars_terrain_curriculum import TerrainCurriculum
from learning.terrain_actor import attach_terrain, terrain_manifest
from learning.sustained_overnight import AuditGame
from learning.sustained_resume import digest, read_resume
from learning.sustained_v2 import Lineage, atomic_save
from physics.combat_rules import EXPERIMENTAL_HYPIXEL, VANILLA
from physics.native_event_wave import validate_library

PANEL = ("B-73907","peer","Max","Fixed","Counterstep","ReentryCycle","HumanReentryLive")
EVAL_SEED = 1987142400
PROFILES = {"vanilla": VANILLA, "hypixel-experimental": EXPERIMENTAL_HYPIXEL}


def evaluate(learners, references_, out, summary, iteration, pairs, stopping, eval_seed, anchors,
             profile, rules, panel, configure=None):
    jobs = tuple(evaluation_jobs((*panel, *anchors),eval_seed,pairs))
    for i, learner in enumerate(learners):
        for cap in ((6,12,30) if configure is None else (12,30)):
            for sampled in (True,False):
                for rival in (*panel, *anchors):
                    if stopping():
                        return
                    games = []
                    for job in jobs:
                        if job.rival != rival:
                            continue
                        settings = {}
                        if configure is not None:
                            job, settings = configure(job)
                            settings.pop("guard_scripts")
                        games.append(AuditGame(job,learner.actor,references_,sampled=sampled,combat_rules=rules,
                                              other=learners[1-i].actor if rival=="peer" else anchors.get(rival),
                                              **settings))
                    for g in games:
                        for client in g.players.values():
                            client.modern = CombatInput(replace(client.actor.spec,clicks_per_second=cap))
                    rows = [b.row for b in play_cohort(games)]
                    for row, game in zip(rows, games, strict=True):
                        row["truncated"] = game.outcome.truncated
                        row["draw"] = game.outcome.winner is None and not row["truncated"] and not row["timeouts"]
                    wins = sum(r["win"] for r in rows)
                    timeouts = sum(r["timeouts"] for r in rows)
                    draws = sum(r["draw"] for r in rows)
                    truncated = sum(r["truncated"] for r in rows)
                    cell = dict(profile=profile, court="flat" if configure is None else f"stage-{configure.stage}",
                                lineage="AB"[i], iteration=iteration, cap=cap, sampled=sampled, rival=rival,
                                wins=wins, timeouts=timeouts, draws=draws, truncated=truncated,
                                losses=len(rows)-wins-timeouts-draws-truncated)
                    print(json.dumps(dict(cell, rows=rows)), file=out)
                    print(json.dumps(cell), file=summary)


def resident_source(run, original, cuts=None):
    """Load full per-lineage states and the completed run's historical archive."""
    config = json.loads((run / "config.json").read_text())
    if Path(config["source"]).resolve() != original.resolve():
        raise ValueError("resident run was initialized from a different sustained run")
    with (run / "progress.jsonl").open() as log:
        rows = [json.loads(line) for line in log]
    final = rows[-1]
    if final["kind"] != "finished":
        raise ValueError("resident source has no clean final checkpoint marker")
    iteration = final["iteration"]
    if cuts is not None and any(not 0 <= cut <= iteration for cut in cuts):
        raise ValueError("requested cut is outside the completed run")

    def read(cut):
        path = run / "archive" / f"round-{cut:05}.pt"
        state = torch.load(path, map_location="cpu", weights_only=True)
        if state["iteration"] != cut or len(state["lineages"]) != 2:
            raise ValueError(f"resident checkpoint does not match round {cut}")
        return state, path

    state, final_path = read(iteration)
    archive = {k: Path(v) for k, v in state.get("published", {}).items()}
    if not archive:
        archive = {f"previous-{snapshot.stem}": snapshot.resolve()
                   for snapshot in sorted((run / "archive").glob("league-*.pt"))}
    selected, paths = [], []
    for i, (label, cut) in enumerate(zip("AB", cuts or (iteration, iteration), strict=True)):
        bundle, path = (state, final_path) if cut == iteration else read(cut)
        learner = bundle["lineages"][i]
        update = next((r for r in reversed(rows) if r["kind"] == "update"
                       and r["lineage"] == label and r["iteration"] == cut), None)
        expected = config["initial_ticks"][label] if cut == 0 else None if update is None else update["ticks"]
        if learner["ticks"] != expected:
            raise ValueError(f"resident lineage {label} round {cut} disagrees with progress")
        selected.append(learner)
        paths.append(path)
    return selected, archive, paths


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--library",required=True,type=Path)
    p.add_argument("--artifact-root",type=Path,help="directory containing shared local frozen references")
    p.add_argument("--resident-source", type=Path, help="finished resident run to initialize actor, critic and optimizers")
    p.add_argument("--resident-cuts", nargs=2, type=int, metavar=("A", "B"),
                   help="select different complete resident checkpoint iterations per lineage")
    p.add_argument("--synchronize-blocking", action="store_true", help="close implicit local use invalidation through the simulated FIFO")
    p.add_argument("--unbreakable-equipment", action="store_true", help="disable modeled sword wear")
    p.add_argument("--terrain-panel", action="store_true", help="add fixed P4 and FourRule to working evaluation")
    p.add_argument("--profile", choices=PROFILES, default="vanilla")
    p.add_argument("--decisions", type=int, help="exact additional decisions per lineage, including a short final fragment")
    p.add_argument("--width",type=int,default=1536)
    p.add_argument("--length",type=int,default=32)
    p.add_argument("--workers",type=int,default=6)
    p.add_argument("--threads",type=int,default=4)
    p.add_argument("--iterations",type=int,default=1221)
    p.add_argument("--seconds",type=int,default=7200)
    p.add_argument("--checkpoint-every",type=int,default=64)
    p.add_argument("--eval-every",type=int,default=192)
    p.add_argument("--eval-pairs",type=int,default=4)
    p.add_argument("--eval-seed",type=int,default=EVAL_SEED)
    p.add_argument("--seed",type=int,default=7718441)
    p.add_argument("--terrain-stage",type=int,choices=range(4))
    p.add_argument("--terrain-radius",type=int,default=2)
    p.add_argument("--terrain-limit",type=int,default=1800)
    p.add_argument("--p4-script-weight",type=int,default=1)
    p.add_argument("--enchanted-kits",action="store_true")
    p.add_argument("--execute",action="store_true")
    a = p.parse_args()
    if min(a.width,a.length,a.threads,a.iterations,a.seconds,a.checkpoint_every,a.eval_every,a.eval_pairs) < 1 or (
            a.workers < 2 or a.width % a.workers):
        p.error("positive bounds and a width divisible by at least two workers are required")
    if a.resident_cuts and a.resident_source is None:
        p.error("--resident-cuts requires --resident-source")
    if a.p4_script_weight < 1 or (a.p4_script_weight != 1 and a.terrain_stage is None):
        p.error("use a positive P4 weight and an explicit terrain curriculum stage for overrides")
    if a.enchanted_kits and a.terrain_stage is None:
        p.error("enchanted kits require an explicit terrain curriculum stage")
    configure = (None if a.terrain_stage is None else
                 TerrainCurriculum(a.terrain_stage,a.terrain_limit,a.enchanted_kits,a.p4_script_weight))
    if a.artifact_root:
        a.source,a.output,a.library = a.source.resolve(),a.output.resolve(),a.library.resolve()
        if a.resident_source:
            a.resident_source = a.resident_source.resolve()
        a.artifact_root = str(a.artifact_root.resolve())
        os.chdir(a.artifact_root)
    if a.output.exists():
        p.error("use a new output directory")
    torch.set_num_threads(a.threads)
    validate_library(a.library)
    resume = read_resume(a.source)
    prior_archive = {}
    if a.resident_source is None:
        weights = [load_actor(a.source/ANCHORS[k],None) for k in "AB"]
        if [state["ticks"] for state in resume.states] != [state["ticks"] for state,_ in weights]:
            p.error("source continuation counters and anchor checkpoints differ")
    else:
        states, prior_archive, cuts = resident_source(a.resident_source, a.source, a.resident_cuts)
        if [s["seed"] for s in states] != [s["seed"] for s in resume.states]:
            p.error("resident and sustained lineage seeds differ")
        weights = [(s, hydrate_weights(s, None)) for s in states]
    for state,_ in weights:
        if "terrain" in state and (configure is None or state["terrain"]["radius"] != a.terrain_radius):
            p.error("terrain continuations require an explicit stage and the checkpoint's observation radius")
    if a.decisions is not None and (a.decisions < a.width or a.decisions % a.width):
        p.error("decision budget must be a positive multiple of arena width")
    target = a.decisions if a.decisions is not None else a.width*a.length*a.iterations
    profiles = ("vanilla",) if a.profile == "vanilla" else (a.profile, "vanilla")
    profile_rules = {name: replace(PROFILES[name], unbreakable_equipment=a.unbreakable_equipment,
                                   synchronize_blocking=a.synchronize_blocking) for name in profiles}
    panel = (*PANEL, "P4", "FourRule") if a.terrain_panel else PANEL
    cut_hashes = [digest(cut) for cut in cuts] if a.resident_source else []
    source_iterations = [int(cut.stem.split("-")[-1]) for cut in cuts] if a.resident_source else []
    # A process restart builds a new arena bank; in-flight queues are not serialized.
    arena_seed = a.seed ^ int(cut_hashes[0][:12], 16) if cut_hashes and a.profile != "vanilla" else a.seed
    manifest = dict(vars(a),source=str(a.source.resolve()),output=str(a.output.resolve()),
                    library=str(a.library.resolve()),library_sha256=digest(a.library),
                    decisions_per_lineage=target,
                    resident_source=str(a.resident_source.resolve()) if a.resident_source else None,
                    resident_cut_sha256=cut_hashes[0] if len(set(cut_hashes)) == 1 else None,
                    resident_cuts_by_lineage=dict(zip("AB", source_iterations)),
                    resident_cut_hashes_by_lineage=dict(zip("AB", cut_hashes)),
                    initial_ticks={k:s["ticks"] for k,(s,_) in zip("AB",weights,strict=True)},
                    inherited_resident_archive={k:str(v) for k,v in prior_archive.items()},
                    reference={k:digest(a.source/v) for k,v in ANCHORS.items()},
                    combat_profiles={name:asdict(profile_rules[name]) for name in profiles},
                    source_iteration=0 if not source_iterations else
                        source_iterations[0] if len(set(source_iterations)) == 1 else None,
                    arena_seed=arena_seed,
                    evaluation_cells_per_profile=12*(len(panel)+(2 if a.resident_source else 0)),
                    evaluation_cells_by_court={
                        f"stage-{configure.stage}":8*(len(panel)+(2 if a.resident_source else 0))
                    } if a.terrain_panel and configure else {},
                    independent_eval_seed=a.eval_seed,mix=[55,20,5,10,10],caps=[50,30,20])
    print(json.dumps(manifest,indent=2),flush=True)
    if not a.execute:
        return
    a.output.mkdir(parents=True)
    (a.output/"pid").write_text(f"{os.getpid()}\n")
    (a.output/"config.json").write_text(json.dumps(manifest,indent=2)+"\n")
    (a.output/"archive").mkdir()
    learners = []
    anchors = {}
    for label,(state,actor) in zip("AB",weights,strict=True):
        learner = Lineage(state["seed"],actor.spec,state["critic"],1,1,1)
        if "terrain" in state:
            attach_terrain(learner,a.terrain_radius)
        learner.restore(state)
        if configure is not None and "terrain" not in state:
            # The new residual has an independent initialization per lineage.
            with torch.random.fork_rng(devices=[]):
                torch.manual_seed(state["seed"])
                attach_terrain(learner,a.terrain_radius)
        learners.append(learner)
        if a.resident_source:
            name = f"{label}223" if int(state["ticks"] / 1e6 + .5) == 223 else f"{label}-source"
            if name in prior_archive:
                name = f"{a.resident_source.name}-{name}-{source_iterations['AB'.index(label)]:05d}"
            anchors[name] = actor
            frozen_path = (a.output/"archive"/f"reference-{name}.pt").resolve()
            atomic_save(terrain_manifest(dict(actor=actor.state_dict(),schema=state["schema"]),actor)
                        if "terrain" in state else actor.state_dict(),frozen_path)
            prior_archive[name] = frozen_path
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

    def save(iteration, published):
        path = a.output/"archive"/f"round-{iteration:05}.pt"
        atomic_save(dict(iteration=iteration, lineages=[terrain_manifest(s.state(),s.actor) for s in learners],
                         published={k:str(v) for k,v in published.items()}), path)
        return path

    def evaluation(iteration):
        for profile in profiles:
            evaluate(learners,frozen,evaluations,summaries,iteration,a.eval_pairs,stopping,a.eval_seed,anchors,
                     profile,profile_rules[profile],panel)
            if a.terrain_panel and configure is not None and not stopping():
                evaluate(learners,frozen,evaluations,summaries,iteration,a.eval_pairs,stopping,a.eval_seed+100_000,
                         anchors,profile,profile_rules[profile],panel,configure)

    with ExitStack() as stack:
        log = stack.enter_context((a.output/"progress.jsonl").open("x",buffering=1))
        evaluations = stack.enter_context((a.output/"evaluation.jsonl").open("x",buffering=1))
        summaries = stack.enter_context((a.output/"evaluation-summary.jsonl").open("x",buffering=1))
        pools = [stack.enter_context(ShardedCollector(a.source,a.library,learner.actor,a.width,a.length,a.workers,
                  lineage=i,seed=arena_seed+i,mixed=True,peer=learners[1-i].actor,initial_archives=prior_archive,
                  combat_rules=profile_rules[a.profile],configure=configure)) for i,learner in enumerate(learners)]
        published = dict(prior_archive)
        iteration = decisions = 0
        save(iteration, published)
        evaluation(iteration)
        while decisions < target and not stopping():
            length = min(a.length, (target-decisions)//a.width)
            # Both rollouts sample from the same generation of the two policies.
            batches = []
            round_start = monotonic()
            for i,pool in enumerate(pools):
                batches.append(pool.collect(peer=learners[1-i].actor,rotate=bool(iteration and iteration%16==0),
                                            archives=published,length=length))
            for i,(s,batch) in enumerate(zip(learners,batches,strict=True)):
                result = update_fragment(s.actor,s.opt,s.critic,s.critic_opt,batch,a.seed+iteration*2+i)
                s.updates += 1
                s.ticks += batch.ticks
                print(json.dumps(dict(kind="update",lineage="AB"[i],iteration=iteration+1,
                                      cumulative_decisions=decisions+a.width*length,ticks=s.ticks,sim_ticks=batch.ticks,**result)),file=log)
            decisions += a.width*length
            iteration += 1
            span = monotonic()-round_start
            for s in learners:
                s.train_seconds += span/2
            print(json.dumps(dict(kind="round",iteration=iteration,seconds=monotonic()-started,
                                  ticks_per_second=sum(b.ticks for b in batches)/span)),file=log)
            if iteration % a.checkpoint_every == 0:
                for i,s in enumerate(learners):
                    label = f'league-{"AB"[i]}-{iteration:05}'
                    if label in published:
                        label = f"{a.output.name}/{label}"
                    path = (a.output/"archive"/f"{label.rsplit('/', 1)[-1]}.pt").resolve()
                    atomic_save(terrain_manifest(dict(actor=s.actor.state_dict(),schema=s.actor.spec.manifest()),s.actor)
                                if configure is not None else s.actor.state_dict(),path)
                    published[label] = path
                save(iteration, published)
            if iteration % a.eval_every == 0 and not stopping():
                evaluation(iteration)
        save(iteration, published)
        if iteration % a.eval_every and not stopping():
            evaluation(iteration)
        print(json.dumps(dict(kind="finished",iteration=iteration,decisions_per_lineage=decisions,matched=decisions==target,
                              reason=("budget" if decisions == target else
                                      "stop" if stop or (a.output/"STOP").exists() else "time"),
                              seconds=monotonic()-started)),file=log)


if __name__ == "__main__":
    main()
