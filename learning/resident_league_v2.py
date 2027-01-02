"""Plan or launch an offline two-lineage flat-ground resident league."""

import argparse
from collections import Counter, defaultdict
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
from learning.native_pool_league import CPS_BANDS, hydrate_weights, load_actor
from learning.native_shards import ShardedCollector
from learning.nextgen_pilot import evaluation_jobs, references
from learning.nextgen_rollout import play_cohort
from learning.bedwars_terrain_curriculum import TerrainCurriculum
from learning import elongated_overnight as elongated
from learning.terrain_actor import attach_multiscale, attach_terrain, terrain_manifest
from physics.terrain_observation import MULTISCALE_SCHEMA
from learning.terrain_overnight import GATE_SEED, GateState, OvernightReviews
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


def resident_source(run, original, cuts=None, *, allow_interrupted=False):
    """Load full per-lineage states and the completed run's historical archive."""
    config = json.loads((run / "config.json").read_text())
    if Path(config["source"]).resolve() != original.resolve():
        raise ValueError("resident run was initialized from a different sustained run")
    with (run / "progress.jsonl").open() as log:
        rows = [json.loads(line) for line in log if line.endswith("\n")]
    if rows and rows[-1]["kind"] == "finished":
        iteration = rows[-1]["iteration"]
    elif allow_interrupted:
        iteration = max(int(path.stem.split("-")[-1]) for path in (run/"archive").glob("round-*.pt"))
    else:
        raise ValueError("resident source has no clean final checkpoint marker")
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
                       and r["lineage"] == label and r["iteration"] <= cut), None)
        if update is None and cut and not allow_interrupted:
            raise ValueError(f"missing lineage {label} update for round {cut}")
        expected = config["initial_ticks"][label] if update is None else update["ticks"]
        if learner["ticks"] != expected:
            raise ValueError(f"resident lineage {label} round {cut} disagrees with progress")
        selected.append(learner)
        paths.append(path)
    return selected, archive, paths


def main():
    invoked = monotonic()
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--library",required=True,type=Path)
    p.add_argument("--artifact-root",type=Path,help="directory containing shared local frozen references")
    p.add_argument("--resident-source", type=Path, help="finished resident run to initialize actor, critic and optimizers")
    p.add_argument("--resident-source-b", type=Path, help="optional different completed source for lineage B")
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
    p.add_argument("--profile-every", type=int, default=0,
                   help="log collection/PPO wall times and sample worker/optimizer detail every N updates")
    p.add_argument("--seed",type=int,default=7718441)
    p.add_argument("--terrain-stage",type=int,choices=range(4))
    p.add_argument("--terrain-stage-b",type=int,choices=range(4),
                   help="select an independent fixed terrain stage for lineage B")
    p.add_argument("--edge-mix",choices=("centered","contested"),
                   help="use the matched increased-exposure terrain assignments")
    p.add_argument("--edge-mix-b", choices=("control", "centered", "contested"),
                   help="override the fixed terrain assignments for lineage B")
    p.add_argument("--cps-profile", choices=("legacy", "wide"),
                   help="compare independent rolling cap distributions, including on reference opponents")
    p.add_argument("--terrain-radius",type=int,default=2)
    p.add_argument("--multiscale-terrain", action="store_true",
                   help="append client-visible support and elevation to a radius-two actor")
    p.add_argument("--terrain-limit",type=int,default=1800)
    p.add_argument("--p4-script-weight",type=int,default=1)
    p.add_argument("--enchanted-kits",action="store_true")
    p.add_argument("--stage-gate-references", type=Path,
                   help="enable staged overnight mode using a completed independent comparison directory")
    p.add_argument("--first-gate-seconds", type=int, default=900)
    p.add_argument("--gate-every-seconds", type=int, default=2700)
    p.add_argument("--elongated-overnight", action="store_true",
                   help="run the exact 30M pilot and independently gate elevated terrain progression")
    p.add_argument("--varied-contested", action="store_true", help="shift 10 points to varied edge starts")
    p.add_argument("--elongated-resume", type=Path,
                   help="resume the latest committed overnight bundle in a new output directory")
    p.add_argument("--execute",action="store_true")
    a = p.parse_args()
    if min(a.width,a.length,a.threads,a.iterations,a.seconds,a.checkpoint_every,a.eval_every,a.eval_pairs) < 1 or (
            a.workers < 2 or a.width % a.workers):
        p.error("positive bounds and a width divisible by at least two workers are required")
    if a.profile_every < 0:
        p.error("--profile-every must be nonnegative")
    resumed = None
    if a.elongated_resume:
        if not a.elongated_overnight or a.resident_source or a.resident_cuts:
            p.error("elongated resume requires the overnight mode and selects its own resident source")
        a.elongated_resume = a.elongated_resume.resolve()
        a.resident_source = a.elongated_resume
    if (a.resident_cuts or a.resident_source_b) and a.resident_source is None:
        p.error("--resident-cuts requires --resident-source")
    if a.resident_source_b and a.resident_cuts is None:
        p.error("select both --resident-cuts with --resident-source-b")
    if a.terrain_stage is None and (a.terrain_stage_b is not None or a.edge_mix or a.edge_mix_b):
        p.error("terrain overrides require --terrain-stage")
    if a.stage_gate_references and (
            a.terrain_stage != 1 or not a.synchronize_blocking or not a.unbreakable_equipment
            or a.profile != "vanilla" or min(a.first_gate_seconds,a.gate_every_seconds) < 1
            or a.first_gate_seconds >= a.seconds or a.terrain_stage_b is not None or a.edge_mix or a.edge_mix_b):
        p.error("staged mode requires vanilla Stage 1, both integrity rules, and a gate before the time cap")
    if (a.terrain_stage_b is not None or a.edge_mix_b) and a.terrain_panel:
        p.error("use the independent course review for different learner stages")
    if a.stage_gate_references:
        a.stage_gate_references = a.stage_gate_references.resolve()
    if a.p4_script_weight < 1 or (a.p4_script_weight != 1 and a.terrain_stage is None):
        p.error("use a positive P4 weight and an explicit terrain curriculum stage for overrides")
    if a.enchanted_kits and a.terrain_stage is None:
        p.error("enchanted kits require an explicit terrain curriculum stage")
    overnight_pilot = 30_001_152
    pilot_decisions = a.decisions if a.elongated_overnight and a.decisions is not None else overnight_pilot
    if a.elongated_overnight and (
            a.terrain_stage != 1 or a.terrain_stage_b is not None or a.stage_gate_references or a.terrain_panel
            or a.edge_mix or a.edge_mix_b or a.profile != "vanilla" or a.cps_profile != "wide"
            or not a.synchronize_blocking or not a.unbreakable_equipment or not a.resident_source
            or a.width != 1536 or a.length != 32
            or not a.width <= pilot_decisions <= overnight_pilot
            or a.seconds > 28_800 or (a.decisions is None and a.iterations*a.width*a.length <= pilot_decisions)):
        p.error("elongated overnight mode requires the vanilla terrain pilot configuration and an 8 h maximum")
    if a.varied_contested and not a.elongated_overnight:
        p.error("varied contested terrain requires elongated curriculum mode")
    configure = (None if a.terrain_stage is None else
                 TerrainCurriculum(a.terrain_stage,a.terrain_limit,a.enchanted_kits,a.p4_script_weight,edge_mix=a.edge_mix,
                                   elongated=a.elongated_overnight, varied_contested=a.varied_contested))
    configure_b = configure
    if a.terrain_stage_b is not None or a.edge_mix_b is not None:
        edge_mix_b = a.edge_mix if a.edge_mix_b is None else a.edge_mix_b
        configure_b = replace(configure, stage=a.terrain_stage if a.terrain_stage_b is None else a.terrain_stage_b,
                              edge_mix=None if edge_mix_b == "control" else edge_mix_b)
    if a.resident_source_b:
        a.resident_source_b = a.resident_source_b.resolve()
    if a.artifact_root:
        a.source,a.output,a.library = a.source.resolve(),a.output.resolve(),a.library.resolve()
        if a.resident_source:
            a.resident_source = a.resident_source.resolve()
        a.artifact_root = str(a.artifact_root.resolve())
        os.chdir(a.artifact_root)
    if a.output.exists():
        p.error("use a new output directory")
    torch.set_num_threads(a.threads)
    library = validate_library(a.library)
    if a.multiscale_terrain and (configure is None or a.terrain_radius != 2
                                 or not hasattr(library, "swordbot_wave_multiscale")):
        p.error("multiscale requires stage terrain, radius two, and a rebuilt native library")
    resume = read_resume(a.source)
    prior_archive = {}
    if a.resident_source is None:
        weights = [load_actor(a.source/ANCHORS[k],None) for k in "AB"]
        if [state["ticks"] for state in resume.states] != [state["ticks"] for state,_ in weights]:
            p.error("source continuation counters and anchor checkpoints differ")
    else:
        primary_cuts = (a.resident_cuts[0],)*2 if a.resident_source_b else a.resident_cuts
        states, prior_archive, cuts = resident_source(a.resident_source, a.source, primary_cuts,
                                                    allow_interrupted=bool(a.elongated_resume))
        if a.resident_source_b:
            cut_b = a.resident_cuts[1]
            other_states, other_archive, other_paths = resident_source(a.resident_source_b, a.source, (cut_b,cut_b))
            for name,path in other_archive.items():
                if name in prior_archive and prior_archive[name] != path:
                    alternate = f"{a.resident_source_b.name}/{name}"
                    if alternate in prior_archive and prior_archive[alternate] != path:
                        raise ValueError(f"conflicting historical archive {alternate}")
                    prior_archive[alternate] = path
                else:
                    prior_archive[name] = path
            states[1], cuts[1] = other_states[1], other_paths[1]
        if [s["seed"] for s in states] != [s["seed"] for s in resume.states]:
            p.error("resident and sustained lineage seeds differ")
        weights = [(s, hydrate_weights(s, None)) for s in states]
    for state,_ in weights:
        if state.get("terrain", {}).get("schema") == MULTISCALE_SCHEMA and not a.multiscale_terrain:
            p.error("multiscale checkpoints require --multiscale-terrain")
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
    independent = [elongated.Progress(), elongated.Progress()] if a.elongated_overnight else None
    if a.elongated_resume:
        prior = torch.load(cuts[0],map_location="cpu",weights_only=True)
        resumed = prior["elongated_overnight"]
        previous = json.loads((a.elongated_resume/"config.json").read_text())
        for key in ("seed","width","length","workers","threads","seconds","iterations","decisions","terrain_radius",
                    "p4_script_weight","terrain_limit","enchanted_kits","checkpoint_every","cps_profile","multiscale_terrain","varied_contested"):
            if previous.get(key, False if key in ("multiscale_terrain", "varied_contested") else None) != getattr(a,key):
                p.error(f"resume configuration changed: {key}")
        independent = [elongated.Progress(**state) for state in resumed["lineages"]]
        if resumed["elapsed"] >= a.seconds or not any(s.active for s in independent):
            p.error("the saved run has exhausted its time budget or both lineages are stopped")
        baseline_dir = Path(resumed["baseline"])
        if not (baseline_dir/"metrics.json").is_file() and resumed["iteration"]:
            p.error("saved overnight run is missing its original working baseline")
    gate_state = reviews = None
    gate_refs = {}
    if a.stage_gate_references:
        comparison = a.stage_gate_references
        for filename in ("plan.json","duels.jsonl","edge.jsonl"):
            if not (comparison/filename).is_file():
                p.error(f"missing independent review artifact {comparison/filename}")
        compared_models = json.loads((comparison/"plan.json").read_text())["models"]
        gate_refs = {k:compared_models[k] for k in ("A-start","B-start","A223","B223")}
        for path in gate_refs.values():
            load_actor(Path(path),None)
        gate_state = GateState(configure.stage,configure.rehearsal)
    manifest = dict(vars(a),elongated_resume=str(a.elongated_resume) if a.elongated_resume else None,
                    pilot_decisions_per_lineage=pilot_decisions if independent else None,
                    independent_gates=(dict(seed=elongated.SEED,pairs=elongated.PAIRS,interval=elongated.INTERVAL,
                                            patience=elongated.PATIENCE) if independent else None),source=str(a.source.resolve()),output=str(a.output.resolve()),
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
                    evaluation_cells_per_profile=0 if gate_state or independent else 12*(len(panel)+(2 if a.resident_source else 0)),
                    evaluation_cells_by_court={
                        f"stage-{configure.stage}":8*(len(panel)+(2 if a.resident_source else 0))
                    } if a.terrain_panel and configure else {},
                    resident_source_b=str(a.resident_source_b) if a.resident_source_b else None,
                    stage_gate_references=str(a.stage_gate_references) if a.stage_gate_references else None,
                    gate_seed=GATE_SEED if gate_state else None,
                    gate_reference_sha256={k:digest(Path(v)) for k,v in gate_refs.items()},
                    independent_eval_seed=a.eval_seed,mix=[55,20,5,10,10],
                    caps=CPS_BANDS if a.cps_profile == "wide" else [50,30,20])
    if independent:
        missing = [str(path) for path in prior_archive.values() if not path.is_file()]
        if missing:
            p.error(f"missing {len(missing)} inherited snapshots, including {missing[0]}")
        reviews = elongated.Reviews(a.output,a.artifact_root or str(Path.cwd()),asdict(profile_rules[a.profile]),a.workers)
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
        restored_multiscale = state.get("terrain", {}).get("schema") == MULTISCALE_SCHEMA
        if restored_multiscale:
            attach_multiscale(learner)
        learner.restore(state)
        if configure is not None and "terrain" not in state:
            # The new residual has an independent initialization per lineage.
            with torch.random.fork_rng(devices=[]):
                torch.manual_seed(state["seed"])
                attach_terrain(learner,a.terrain_radius)
        if a.multiscale_terrain and not restored_multiscale:
            attach_multiscale(learner)
        learners.append(learner)
        if a.resident_source and not resumed:
            name = f"{label}223" if int(state["ticks"] / 1e6 + .5) == 223 else f"{label}-source"
            if name in prior_archive:
                selected_run = (a.resident_source_b or a.resident_source) if label == "B" else a.resident_source
                name = f"{selected_run.name}-{name}-{source_iterations['AB'.index(label)]:05d}"
            anchors[name] = actor
            frozen_path = (a.output/"archive"/f"reference-{name}.pt").resolve()
            atomic_save(terrain_manifest(dict(actor=actor.state_dict(),schema=state["schema"]),actor)
                        if "terrain" in state else actor.state_dict(),frozen_path)
            prior_archive[name] = frozen_path
    frozen = {k:load_snapshot(v) for k,v in references().items()}
    started = invoked if gate_state or independent else monotonic()
    if resumed:
        started -= resumed["elapsed"]
    iteration = resumed["iteration"] if resumed else 0
    next_review = resumed["next_review"] if resumed else pilot_decisions
    counters = list(resumed["decisions"]) if resumed else [0,0]
    baseline_dir = (Path(resumed["baseline"]) if resumed and iteration else
                    a.output/"gates"/"round-00000")
    if resumed:
        reviews.best = resumed["best"]
    line_seeds = [arena_seed+i for i in range(2)]
    if resumed:
        line_seeds = [(arena_seed << 64) + (iteration << 2) + i for i in range(2)]
    stop = False
    stagnation = False

    def request_stop(*_):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM,request_stop)
    signal.signal(signal.SIGINT,request_stop)

    def stopping():
        return stop or stagnation or (a.output/"STOP").exists() or monotonic()-started >= a.seconds

    def save(iteration, published):
        path = a.output/"archive"/f"round-{iteration:05}.pt"
        atomic_save(dict(iteration=iteration, lineages=[terrain_manifest(s.state(),s.actor) for s in learners],
                         published={k:str(v) for k,v in published.items()},
                         **(dict(elongated_overnight=dict(iteration=iteration,elapsed=monotonic()-started,
                              lineages=[asdict(state) for state in independent],decisions=counters,
                              baseline=str(baseline_dir),next_review=next_review,best=reviews.best)) if independent else {}),
                         **(dict(gate_state=asdict(gate_state),elapsed=monotonic()-started,
                                 decisions_per_lineage=decisions, arena_seed=arena_seed) if gate_state else {})), path)
        return path

    def evaluation(iteration):
        begin = monotonic()
        for profile in profiles:
            evaluate(learners,frozen,evaluations,summaries,iteration,a.eval_pairs,stopping,a.eval_seed,anchors,
                     profile,profile_rules[profile],panel)
            if a.terrain_panel and configure is not None and not stopping():
                evaluate(learners,frozen,evaluations,summaries,iteration,a.eval_pairs,stopping,a.eval_seed+100_000,
                         anchors,profile,profile_rules[profile],panel,configure)
        if a.profile_every:
            print(json.dumps(dict(kind="evaluation",iteration=iteration,wall_s=monotonic()-begin,
                                  interrupted=stopping())),file=log)

    if gate_state:
        reviews = OvernightReviews(a.output,{k:gate_refs.pop(k) for k in ("A-start","B-start")},
                                   gate_refs,a.artifact_root or str(Path.cwd()),
                                   asdict(profile_rules[a.profile]),a.workers)

    with ExitStack() as stack:
        log = stack.enter_context((a.output/"progress.jsonl").open("x",buffering=1))
        evaluations = stack.enter_context((a.output/"evaluation.jsonl").open("x",buffering=1))
        summaries = stack.enter_context((a.output/"evaluation-summary.jsonl").open("x",buffering=1))
        pool_context = stack.enter_context(ExitStack())

        def open_pool(i):
            settings = configure_b if i and not gate_state else configure
            seed = arena_seed+i
            if independent:
                settings = replace(configure,stage=independent[i].stage)
                seed = line_seeds[i]
            return pool_context.enter_context(ShardedCollector(a.source,a.library,learners[i].actor,a.width,a.length,
                a.workers,lineage=i,seed=seed,mixed=True,peer=learners[1-i].actor,
                initial_archives=published,combat_rules=profile_rules[a.profile],cps_profile=a.cps_profile,
                configure=settings))

        def open_pools():
            return [open_pool(i) if not independent or independent[i].active else None for i in range(2)]

        def independent_review():
            nonlocal next_review
            checkpoint = save(iteration,published)
            begin = monotonic()
            metrics = reviews.run(independent,iteration,checkpoint,stopping,baseline_dir)
            if metrics is None:
                return
            if iteration:
                next_review = max(counters)+elongated.INTERVAL*a.width*a.length
                for label, row in metrics.items():
                    i = "AB".index(label)
                    decision = independent[i].update(row,pilot=counters[i] == pilot_decisions)
                    print(json.dumps(dict(kind="independent-gate",iteration=iteration,lineage=label,
                          stage=independent[i].stage,active=independent[i].active,decision=decision,metrics=row)),file=log)
                    if decision == "advance" or not independent[i].active:
                        pools[i].close()
                        pools[i] = None
                        if independent[i].active and max(counters) < target and not stopping():
                            line_seeds[i] = (arena_seed << 64) + (iteration << 2) + i
                            pools[i] = open_pool(i)
            directory = a.output/"gates"/f"round-{iteration:05d}"
            (directory/"metrics.json").write_text(json.dumps(metrics,indent=2)+"\n")
            print(json.dumps(dict(kind="gate-complete",iteration=iteration,wall_s=monotonic()-begin)),file=log)
            save(iteration,published)

        published = dict(prior_archive)
        decisions = max(counters)
        pools = open_pools()
        if a.profile_every:
            print(json.dumps(dict(kind="setup",wall_s=monotonic()-started,
                                  worker_initialization_s=[pool.setup if pool else None for pool in pools])),file=log)
        save(iteration, published)
        next_gate = a.first_gate_seconds
        if independent:
            if not iteration and not stopping():
                independent_review()
            elif decisions >= next_review and not stopping():
                independent_review()
        elif not gate_state:
            evaluation(iteration)
        while decisions < target and not stopping() and any(pool is not None for pool in pools):
            boundary = min(target,next_review) if independent else target
            length = min(a.length, (boundary-decisions)//a.width)
            batches = [None,None]
            round_start = monotonic()
            for i,pool in enumerate(pools):
                if pool is not None:
                    batches[i] = pool.collect(peer=learners[1-i].actor,rotate=bool(iteration and iteration%16==0),
                                              archives=published,length=length)
            collection_end = monotonic()
            detailed = a.profile_every and (iteration == 0 or (iteration+1) % a.profile_every == 0)
            ppo_profiles = []
            for i,(s,batch) in enumerate(zip(learners,batches,strict=True)):
                if batch is None:
                    continue
                counters[i] += a.width*length
                ppo_profile = defaultdict(float) if detailed else None
                result = update_fragment(s.actor,s.opt,s.critic,s.critic_opt,batch,a.seed+iteration*2+i,
                                         profile=ppo_profile)
                if detailed:
                    ppo_profiles.append(dict(lineage="AB"[i],**ppo_profile) if independent else ppo_profile)
                s.updates += 1
                s.ticks += batch.ticks
                courses = (dict(completed_courses=Counter(row["terrain_course"] for row in batch.completed))
                           if configure is not None else {})
                cadence = (dict(completed_own_cps=Counter(row["cps"] for row in batch.completed),
                                completed_opponent_cps=Counter(row["opponent_cps"] for row in batch.completed))
                           if a.cps_profile is not None else {})
                print(json.dumps(dict(kind="update",lineage="AB"[i],iteration=iteration+1,
                                      cumulative_decisions=counters[i],ticks=s.ticks,sim_ticks=batch.ticks,
                                      **courses,**cadence,**result)),file=log)
            decisions = max(counters)
            iteration += 1
            span = monotonic()-round_start
            active_count = sum(b is not None for b in batches)
            for s,b in zip(learners,batches,strict=True):
                if b is not None:
                    s.train_seconds += span/active_count
            print(json.dumps(dict(kind="round",iteration=iteration,seconds=monotonic()-started,
                                  ticks_per_second=sum(b.ticks for b in batches if b is not None)/span,
                                  decisions_per_second=active_count*a.width*length/span,
                                  **(dict(collection_s=collection_end-round_start,
                                          ppo_wall_s=monotonic()-collection_end) if a.profile_every else {}),
                                  **(dict(stage=gate_state.stage,rehearsal=gate_state.rehearsal) if gate_state else {}))),file=log)
            if detailed:
                print(json.dumps(dict(kind="profile",iteration=iteration,collection=[pool.profile if pool else None for pool in pools],
                                      ppo=ppo_profiles)),file=log)
            if iteration % a.checkpoint_every == 0:
                for i,s in enumerate(learners):
                    if batches[i] is None:
                        continue
                    label = f'league-{"AB"[i]}-{iteration:05}'
                    if label in published:
                        label = f"{a.output.name}/{label}"
                    path = (a.output/"archive"/f"{label.rsplit('/', 1)[-1]}.pt").resolve()
                    atomic_save(terrain_manifest(dict(actor=s.actor.state_dict(),schema=s.actor.spec.manifest()),s.actor)
                                if configure is not None else s.actor.state_dict(),path)
                    published[label] = path
                save(iteration, published)
            if independent and decisions == next_review and not stopping():
                independent_review()
            elif gate_state and monotonic()-started >= next_gate and not stopping():
                checkpoint = save(iteration,published)
                tested_stage = gate_state.stage
                metrics = reviews.run(tested_stage,iteration,checkpoint,stopping)
                if metrics is not None:
                    decision = gate_state.update(metrics)
                    stagnation = decision == "stagnation"
                    print(json.dumps(dict(kind="gate",iteration=iteration,stage=tested_stage,
                                          next_stage=gate_state.stage,rehearsal=gate_state.rehearsal,
                                          decision=decision,metrics=metrics)),file=log)
                    next_gate = monotonic()-started + a.gate_every_seconds
                    if decision in ("advance","more-rehearsal") and not stopping():
                        configure = replace(configure,stage=gate_state.stage,rehearsal=gate_state.rehearsal)
                        # A curriculum change starts new queues. Use a fresh
                        # deterministic segment seed to avoid replaying arenas.
                        arena_seed = (manifest["arena_seed"] << 32) + iteration
                    save(iteration,published)
                    if decision in ("advance","more-rehearsal") and not stopping():
                        pool_context.close()
                        pools = open_pools()
            elif not gate_state and not independent and iteration % a.eval_every == 0 and not stopping():
                evaluation(iteration)
        save(iteration, published)
        if not gate_state and not independent and iteration % a.eval_every and not stopping():
            evaluation(iteration)
        print(json.dumps(dict(kind="finished",iteration=iteration,decisions_per_lineage=decisions,matched=decisions==target,
                              **(dict(decisions_by_lineage=dict(zip("AB",counters))) if independent else {}),
                              reason=("budget" if decisions == target else
                                      "independent-gates" if independent and not any(s.active for s in independent) else
                                      "stagnation" if stagnation else
                                      "stop" if stop or (a.output/"STOP").exists() else "time"),
                              seconds=monotonic()-started)),file=log)


if __name__ == "__main__":
    main()
