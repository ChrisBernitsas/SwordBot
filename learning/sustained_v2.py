"""Offline, independently initialized V2 lineages with competence-gated league play."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from itertools import product
import json
from multiprocessing import get_context
import os
from pathlib import Path
import random
from random import Random
import signal
import subprocess
from time import monotonic

import torch

from learning.bedwars_mixed import ARMOR_CROSS, DISTANCE_BANDS, MixedJob, RTT_RANGES
from learning.bedwars_rollout import load_snapshot
from learning.bedwars_train import FEATURES, LR
from learning.combat_space import CombatSpec
from learning.league_sequence_ppo import update
from learning.nextgen_pilot import EVAL, LEARNED, metrics, references, state_bytes
from learning.nextgen_report import armor_group, latency_group, stratify, summary
from learning.nextgen_rollout import Actor, Critic, Game, play_cohort
from learning.sustained_resume import (
    complete_evaluations, digest, durable_save, evaluation_key, read_resume, restore_rng, save_bundle,
)

# Gate figures concern sampled wins. Confirm on two disjoint sets of seats/scenarios.
GATES = (("Passive", .70, .25), ("Retaliation", .60, .25), ("Easy", .50, .25))
STAGES = ("contact", "retaliation", "sparring", "league")
SCRIPTS = ("Easy", "Medium", "Hard", "Max", "Fixed", "HumanReentry", "P4", "FourRule",
           "Reset", "Critical", "BlockTrade", "Spacing")
MAX_FIGHT = 300
PRETRAINED_CRITIC = Path("out/critic-probe-independent-v1/pretrained.pt")
DEFAULTS = dict(ticks=40_000_000, seconds=28_800, seeds=(164113, 168307), workers=8, fights=96,
                width=12, rollout_backend="python", attacks=3, cps=30, checkpoint_every=1_000_000,
                gate_every=500_000, eval_every=3_000_000, gate_pairs=32, eval_replicas=2, direct_pairs=48)
MUTABLE = {"ticks", "seconds", "workers", "width", "rollout_backend"}


def initialize(spec, snapshots):
    torch.set_num_threads(1)
    global SPEC, FROZEN, BASELINE
    SPEC, BASELINE = spec, snapshots.get("B-73907")
    FROZEN = {name: load_snapshot(data) for name, data in snapshots.items()}


def new_actor(spec):
    actor = Actor("D", None, spec=spec, allow_multi_tap=True)
    with torch.no_grad():
        # Start with frequent neutral decisions and all legal actions available.
        # This is a trainable initialization; it never replaces an action.
        yaw, pitch, _, _, jump, _, attack, sneak, use = actor.policy.output.bias.split(spec.sizes)
        yaw.add_(torch.tensor([-abs(n) / 140 for n in spec.manifest()["yaw_counts"]]))
        pitch.add_(torch.tensor([-abs(n) / 70 for n in spec.manifest()["pitch_counts"]]))
        jump[0] = sneak[0] = 1.
        use[0] = 1.5
        attack.copy_(torch.tensor([0., 0., -1., -1.5][:len(attack)]))
    return actor


def run_wave(task):
    state, opponents, jobs, training, sampled, swap = task
    actor = Actor("A", BASELINE).eval() if state is None else hydrate(state)
    rivals = {label: actor if data is None else hydrate(data) for label, data in opponents.items()}
    return play_cohort([Game(job, actor, FROZEN, other=rivals.get(job.rival), sampled=sampled,
                             training=training, measure=not training, swap_roles=swap) for job in jobs])


def hydrate(data, spec=None):
    with torch.random.fork_rng(devices=[]):
        actor = Actor("D", None, spec=SPEC if spec is None else spec, allow_multi_tap=True)
    actor.load_state_dict(torch.load(BytesIO(data), map_location="cpu", weights_only=True))
    return actor.eval()


def collect(pool, state, jobs, *, opponents=None, training=False, sampled=True, width=12, swap=False):
    tasks = []
    for start in range(0, len(jobs), width):
        group = jobs[start:start+width]
        names = {j.rival for j in group}
        weights = {n: data for n, data in (opponents or {}).items() if n in names}
        tasks.append((state, weights, group, training, sampled, swap))
    if not pool:
        return [bout for task in tasks for bout in run_wave(task)]
    return [bout for wave in pool.map(run_wave, tasks) for bout in wave]


def collect_native(library, actor, jobs, *, frozen, opponents, width, sampled=True, profile=None):
    from learning.native_rollout import play_native

    if width <= 0:
        raise ValueError("expected a positive native arena width")
    # Snapshot weights are frozen for the entire cohort. The learner is updated
    # synchronously once this function returns.
    names = {job.rival for job in jobs}
    rivals = {label: actor if data is None else hydrate(data, actor.spec)
              for label, data in opponents.items() if label in names}
    return [bout for start in range(0, len(jobs), width)
            for bout in play_native(library, [
                Game(job, actor, frozen, other=rivals.get(job.rival), sampled=sampled,
                     training=True, measure=False) for job in jobs[start:start+width]
            ], profile=profile)]


def foundation(job):
    return replace(job, stratum="one-hit", band="close", armor=("diamond", "unarmored"),
                   rtt=((0, 20), (0, 20)), yaw=min(12, job.yaw), tick_limit=120)


def scenario_job(seed, seat, rival, *, rng):
    return MixedJob(seed, seat, rival, "mixed",
                    rng.choices(tuple(DISTANCE_BANDS), (30, 50, 20))[0],
                    rng.choice(ARMOR_CROSS), rng.choice(RTT_RANGES), rng.choice((20, 55, 100)))


def training_job(seed, seat, stage, peer, archives):
    rng = Random(seed ^ 0xD22A)
    job = scenario_job(seed, seat, "", rng=rng)
    if stage == 0:
        rival = rng.choices(("Passive", "Limited"), (88, 12))[0]
        return foundation(replace(job, rival=rival))
    if stage == 1:
        rival = rng.choices(("Passive", "Limited", "Retaliation", "Easy"), (15, 38, 37, 10))[0]
        job = replace(job, rival=rival, band=rng.choice(("close", "close", "approach")),
                      armor=rng.choice((("diamond", "diamond"), ("mixed", "mixed"))), yaw=rng.choice((25, 50)),
                      hp=((16., 20.), (6., 13.)))
        return foundation(job) if rival == "Passive" else job
    if stage == 2:
        rival = rng.choices(("Limited", "Retaliation", "Easy", "Medium", "Hard", "self"),
                            (10, 20, 35, 15, 5, 15))[0]
        return replace(job, rival=rival)
    draw = rng.random()
    if draw < .35:
        rival = rng.choice(("self", peer)) if peer else "self"
    elif draw < .70:
        rival = rng.choice(archives) if archives and rng.random() < .5 else rng.choice(LEARNED)
    elif draw < .90:
        rival = rng.choice(SCRIPTS)
    else:
        rival = rng.choice(("Easy", "Max", "Fixed"))
        return replace(job, rival=rival, stratum="rehearsal", band="close")
    return replace(job, rival=rival)


def gate_jobs(stage, probe, pairs):
    rival = GATES[stage][0]
    jobs = []
    for i in range(pairs):
        seed = 542_000_000 + stage * 100_000_000 + probe * 4096 + i
        job = scenario_job(seed, 0, rival, rng=Random(seed))
        if stage == 0:
            job = foundation(job)
        elif stage == 1:
            job = replace(job, band=("close", "approach")[i % 2], yaw=45,
                          armor=("diamond", "diamond"), hp=((16., 20.), (6., 13.)))
        for seat in (0, 1):
            jobs.append(replace(job, side=seat))
    return jobs


def panel_jobs(replicas):
    # Opponent allocations never change with training seed, phase, or observed performance.
    cells = list(product(DISTANCE_BANDS, ARMOR_CROSS, RTT_RANGES, range(replicas)))
    allocation = [EVAL[i % len(EVAL)] for i in range(len(cells))]
    Random(762902).shuffle(allocation)
    return [MixedJob(864_377_000 + i, seat, rival, "audit", band, kit, rtt, (25, 60, 100)[i % 3])
            for i, ((band, kit, rtt, _), rival) in enumerate(zip(cells, allocation, strict=True))
            for seat in (0, 1)]


def retention_jobs(pairs):
    return [MixedJob(866_287_000 + i * pairs + j, seat, rival, "anchor", "close",
                     ("diamond", "diamond"), RTT_RANGES[0], 25)
            for i, rival in enumerate(("Max", "Fixed", "Counterstep"))
            for j in range(pairs)
            for seat in (0, 1)]


def direct_jobs(label, count):
    return [scenario_job(865_491_000 + i, i % 2, label, rng=Random(49248+i))
            for i in range(count)]


def atomic_save(value, path):
    temporary = path.with_suffix(".pending")
    torch.save(value, temporary)
    temporary.replace(path)


class Lineage:
    def __init__(self, seed, spec, pretrained, interval, evaluation, gate):
        torch.manual_seed(seed)
        self.seed = seed
        self.actor = new_actor(spec)
        self.critic = Critic(FEATURES)
        self.critic.load_state_dict(pretrained)
        self.opt = torch.optim.Adam(self.actor.parameters(), lr=1e-4)
        self.critic_opt = torch.optim.Adam(self.critic.parameters(), lr=LR)
        self.rng = Random(seed)
        self.ticks = self.updates = self.ordinal = self.stage = self.passes = self.probe = 0
        self.train_seconds = 0.
        self.next_save, self.next_eval, self.next_gate = interval, evaluation, gate
        self.saved = None
        self.baseline = {}
        self.last_evaluation = None

    @property
    def label(self):
        return f"v2-{self.seed}"

    def state(self):
        return dict(schema=self.actor.spec.manifest(), seed=self.seed, ticks=self.ticks, updates=self.updates,
                    stage=STAGES[self.stage], scene_rng=self.rng.getstate(), ordinal=self.ordinal,
                    actor=self.actor.state_dict(), critic=self.critic.state_dict(),
                    optimizer=self.opt.state_dict(), critic_optimizer=self.critic_opt.state_dict(),
                    passes=self.passes, probe=self.probe, train_seconds=self.train_seconds,
                    next_save=self.next_save, next_gate=self.next_gate, next_eval=self.next_eval,
                    baseline=self.baseline, last_evaluation=self.last_evaluation)

    def restore(self, state):
        if state["seed"] != self.seed or CombatSpec.from_manifest(state["schema"]) != self.actor.spec:
            raise ValueError(f"wrong seed or schema for {self.label}")
        self.actor.load_state_dict(state["actor"])
        self.critic.load_state_dict(state["critic"])
        self.opt.load_state_dict(state["optimizer"])
        self.critic_opt.load_state_dict(state["critic_optimizer"])
        self.rng.setstate(state["scene_rng"])
        self.stage = STAGES.index(state["stage"])
        for attr in ("ticks", "updates", "ordinal", "passes", "probe", "train_seconds", "next_save", "next_gate",
                     "next_eval", "baseline", "last_evaluation"):
            setattr(self, attr, state[attr])

    def save(self, folder):
        if self.saved is not None and self.saved[0] == self.ticks:
            return self.saved[1]
        path = folder / f"{self.label}-{self.ticks:09d}.pt"
        atomic_save(self.state(), path)
        self.saved = self.ticks, path
        return path

    def jobs(self, count, peer, archives):
        result = []
        for _ in range(count):
            seed = (1 << 61) + self.rng.getrandbits(52)
            result.append(training_job(seed, self.ordinal % 2, self.stage, peer, archives))
            self.ordinal += 1
        return result


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--resume-from", type=Path, help="read a finished or stopped run into a new output directory")
    p.add_argument("--allow-backend-change", action="store_true",
                   help="acknowledge a different collector, batch width or native binary")
    p.add_argument("--ticks", type=int, help="total server-tick ceiling per lineage, including source progress")
    p.add_argument("--seconds", type=int, help="wall clock cap across both lineages for this invocation")
    p.add_argument("--seeds", nargs="+", type=int)
    p.add_argument("--workers", type=int)
    p.add_argument("--fights", type=int, help="completed fights per synchronous PPO cohort")
    p.add_argument("--width", type=int, help="active arenas per task or native training wave")
    p.add_argument("--rollout-backend", choices=("python", "native"))
    p.add_argument("--native-library", type=Path, help="built event-wave library for native training collection")
    p.add_argument("--attacks", type=int, choices=(1, 2, 3))
    for field in ("cps", "checkpoint_every", "gate_every", "eval_every", "gate_pairs", "eval_replicas", "direct_pairs"):
        p.add_argument("--" + field.replace("_", "-"), type=int)
    return p


def resolve_options(args, resume):
    for key, default in DEFAULTS.items():
        inherited = resume.config.get(key, default) if resume else default
        specified = getattr(args, key)
        if specified is None:
            setattr(args, key, inherited)
        elif resume and key not in MUTABLE and specified != inherited:
            raise ValueError(f"continuation must preserve --{key.replace('_', '-')}")
    if resume and args.output.resolve().is_relative_to(resume.source):
        raise ValueError("continuation output must be outside the source run")
    if args.rollout_backend == "native":
        if args.native_library is None and resume and resume.config.get("native_library"):
            args.native_library = Path(resume.config["native_library"])
        if args.native_library is None:
            raise ValueError("native collection requires a built --native-library")
        from physics.native_event_wave import validate_library
        validate_library(args.native_library)
    elif args.native_library is not None:
        raise ValueError("--native-library requires the native backend")
    library_hash = digest(args.native_library) if args.native_library else None
    if resume and not args.allow_backend_change and (
        args.rollout_backend != resume.config.get("rollout_backend", "python")
        or args.width != resume.config["width"]
        or library_hash != resume.config.get("native_library_sha256")
    ):
        raise ValueError("changing the collector, width or library requires --allow-backend-change after parity review")
    return library_hash


def contract(spec, snapshots, critic_hash):
    return dict(schema=spec.manifest(), gamma=1., gae=.95, actor_lr=1e-4, critic_lr=LR,
                references={n: sha256(blob).hexdigest() for n, blob in snapshots.items()},
                critic_sha256=critic_hash, gates=GATES, stages=STAGES)


def evaluation_banks(label, peers):
    return {("sampled", f"foundation:{opponent}") for opponent, _, _ in GATES} | {
        (mode, bank) for mode in ("sampled", "greedy")
        for bank in ("crossed", "retention", *LEARNED, *(f"peer:{peer}" for peer in peers if peer != label))
    }


def recover_legacy(state, rows, completed, config):
    """Rebuild fields absent from the original runner's per-lineage checkpoints."""
    label = f"v2-{state['seed']}"
    local = [row for row in rows if row.get("lineage") == label]
    updates = [row for row in local if row["kind"] == "update"]
    ticks = state["ticks"]
    if (len(updates) != state["updates"] or sum(row["rollout_fights"] for row in updates) != state["ordinal"]
            or (updates[-1]["ticks"] if updates else 0) != ticks
            or sum(row["rollout_ticks"] for row in updates) != ticks):
        raise ValueError(f"legacy progress counters disagree for {label}")
    gates = [row for row in local if row["kind"] == "gate"]
    gate = gates[-1] if gates else None
    stage = gate["stage"] if gate else STAGES[0]
    passes = gate["consecutive"] if gate and gate["stage"] != STAGES[-1] else 0
    baselines = {}
    for row in local:
        if row["kind"] == "evaluation" and row.get("win_point_change") == 0:
            baselines.setdefault((row["bank"], row["mode"]), (row["result"]["win"], row["wall_seconds"]))
    by_tick = defaultdict(set)
    for key_label, when, bank, mode in completed:
        if key_label == label:
            by_tick[when].add((mode, bank.split("@")[0]))
    required = evaluation_banks(label, tuple(f"v2-{seed}" for seed in config["seeds"]))
    last = max((when for when, banks in by_tick.items() if required <= banks), default=None)
    return dict(state, stage=stage, passes=passes, probe=gate["probe"] if gate else 0,
                train_seconds=updates[-1]["active_seconds"] if updates else 0.,
                next_save=(ticks//config["checkpoint_every"]+1)*config["checkpoint_every"],
                next_gate=(gate["ticks"] if gate else 0) + config["gate_every"],
                next_eval=((last or 0)//config["eval_every"]+1)*config["eval_every"],
                baseline=baselines, last_evaluation=last)


def main():
    p = parser()
    args = p.parse_args()
    try:
        resume = read_resume(args.resume_from) if args.resume_from else None
        library_hash = resolve_options(args, resume)
    except (OSError, ValueError) as exc:
        p.error(str(exc))
    if (min(args.ticks, args.seconds, args.fights, args.width, args.cps, args.checkpoint_every,
            args.gate_every, args.eval_every, args.gate_pairs, args.eval_replicas, args.direct_pairs) <= 0
            or args.ticks < MAX_FIGHT or args.workers < 1 or len(set(args.seeds)) != len(args.seeds)
            or any(seed < 0 for seed in args.seeds)):
        p.error("require positive bounds, at least 300 ticks, and unique nonnegative seeds")

    start = monotonic()
    torch.set_num_threads(1)
    random.seed(args.seeds[0])
    spec = CombatSpec(args.attacks, args.cps, history=10)
    snapshots = references()
    frozen = ({label: load_snapshot(data) for label, data in snapshots.items()}
              if args.rollout_backend == "native" else {})
    critic_data = PRETRAINED_CRITIC.read_bytes()
    pretrained = torch.load(BytesIO(critic_data), map_location="cpu", weights_only=True)
    semantics = contract(spec, snapshots, sha256(critic_data).hexdigest())
    if resume and resume.config.get("torch_version", str(torch.__version__)) != str(torch.__version__):
        p.error("continuation requires the same PyTorch version")
    if resume and any(json.dumps(value, sort_keys=True) != json.dumps(resume.config.get(key), sort_keys=True)
                      for key, value in semantics.items()):
        p.error("source and current training schema, mechanics settings or frozen references differ")
    wall_base = resume.wall_seconds if resume else 0.
    evaluation_width = resume.config.get("evaluation_width", resume.config["width"]) if resume else args.width
    completed = complete_evaluations(resume.rows) if resume else set()
    lineages = [Lineage(seed, spec, pretrained, args.checkpoint_every, args.eval_every, args.gate_every)
                for seed in args.seeds]
    if resume:
        states = {state["seed"]: state for state in resume.states}
        if len(resume.states) != len(lineages) or set(states) != set(args.seeds):
            p.error("source does not contain exactly the configured lineages")
        for learner in lineages:
            state = states[learner.seed]
            learner.restore(state if resume.rng is not None else
                            recover_legacy(state, resume.rows, completed, resume.config))
        if any(learner.ticks > args.ticks for learner in lineages):
            p.error("--ticks cannot be below source progress")
        restore_rng(resume.rng)
    args.output.mkdir(parents=True, exist_ok=False)
    history = resume.copy_into(args.output) if resume else {}
    config = dict(vars(args), output=str(args.output), resume_from=str(resume.source) if resume else None,
                  native_library=str(args.native_library.resolve()) if args.native_library else None,
                  native_library_sha256=library_hash, evaluation_width=evaluation_width, **semantics,
                  commit=subprocess.check_output(("git", "rev-parse", "HEAD"), text=True).strip(),
                  torch_version=str(torch.__version__))
    config_path = args.output / "config.json"
    with config_path.open("x") as stream:
        stream.write(json.dumps(config, indent=2) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    config_hash = digest(config_path)
    (args.output / "pid").write_text(f"{os.getpid()}\n")
    interrupted = False

    def request_stop(_signal, _frame):
        nonlocal interrupted
        interrupted = True

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)

    def stopping():
        return interrupted or (args.output / "STOP").exists() or monotonic() - start >= args.seconds

    for learner in lineages:
        learner.save(args.output)

    def wall_time():
        return wall_base + monotonic() - start

    mode = "a" if resume else "x"
    with (args.output / "progress.jsonl").open(mode, buffering=1) as progress, \
         (args.output / "evaluation.jsonl").open(mode, buffering=1) as evaluation, \
         ProcessPoolExecutor(args.workers, mp_context=get_context("spawn"), initializer=initialize,
                             initargs=(spec, snapshots)) as pool:
        def log(kind, learner=None, **fields):
            identity = {} if learner is None else dict(lineage=learner.label, ticks=learner.ticks,
                updates=learner.updates, stage=STAGES[learner.stage], active_seconds=learner.train_seconds)
            row = dict(kind=kind, wall_seconds=wall_time(), **identity, **fields)
            encoded = json.dumps(row)
            print(encoded, file=progress, flush=True)
            print(encoded, flush=True)
            return row

        def score_bank(learner, label, jobs, mode, *, opponents=None, reciprocal=False):
            saved = state_bytes(learner.actor.state_dict()) if learner else None
            sampled = mode == "sampled"
            raw = collect(pool, saved, jobs, opponents=opponents, sampled=sampled, width=evaluation_width)
            if reciprocal and not stopping():
                reverse = [replace(j, side=1-j.side) for j in jobs]
                raw.extend(collect(pool, saved, reverse, opponents=opponents, sampled=sampled,
                                   width=evaluation_width, swap=True))
            rows = [bout.row for bout in raw]
            result = summary(rows)
            fields = {}
            key = label, mode
            if learner is not None and label != "gate" and (not reciprocal or len(rows) == 2*len(jobs)):
                initial, seconds = learner.baseline.setdefault(key, (result["win"], wall_time()))
                change = 100 * (result["win"] - initial)
                fields = dict(win_point_change=change,
                              win_points_per_million_ticks=change * 1e6 / learner.ticks if learner.ticks else None,
                              win_points_per_wall_hour=change * 3600 / max(wall_time()-seconds, 1.))
            event = log("evaluation", learner, bank=label, mode=mode, result=result,
                        **({"lineage": "B-73907", "ticks": 0} if learner is None else {}),
                        complete=not reciprocal or len(rows) == 2*len(jobs), **fields)
            print(json.dumps(dict(**event, rows=rows, by_armor=stratify(rows, armor_group),
                                  by_rtt=stratify(rows, latency_group), by_distance=stratify(rows, lambda r: r["band"]),
                                  by_rival=stratify(rows, lambda r: r["rival"]))), file=evaluation, flush=True)
            if event["complete"] and label != "gate":
                completed.add(evaluation_key(event))
            return result

        def evaluate(learner):
            def bank(label, jobs, mode, **kwargs):
                identity = (learner.label, learner.ticks) if learner else ("B-73907", 0)
                key = (*identity, label, mode)
                if key not in completed and not stopping():
                    score_bank(learner, label, jobs, mode, **kwargs)
                return key in completed

            if learner is not None:
                for stage, (opponent, _, _) in enumerate(GATES):
                    if not bank(f"foundation:{opponent}", gate_jobs(stage, 0, args.gate_pairs), "sampled"):
                        return False
            for mode in ("sampled", "greedy"):
                if not bank("crossed", panel_jobs(args.eval_replicas), mode):
                    return False
                if not bank("retention", retention_jobs(args.direct_pairs), mode):
                    return False
                if learner is None:
                    continue
                for rival in LEARNED:
                    if not bank(rival, direct_jobs(rival, args.direct_pairs), mode, reciprocal=True):
                        return False
                for peer in lineages:
                    if peer is learner:
                        continue
                    data = state_bytes(peer.actor.state_dict())
                    if not bank(f"peer:{peer.label}@{peer.ticks}", direct_jobs(peer.label, args.direct_pairs),
                                mode, opponents={peer.label: data}, reciprocal=True):
                        return False
            if learner is not None:
                learner.last_evaluation = learner.ticks
            return True

        archive_hashes = {}

        def checkpoint():
            save_bundle(args.output, lineages, history, progress, evaluation, wall_time(), config_hash, archive_hashes)

        def scheduled(learner):
            if not stopping() and learner.stage < len(GATES) and learner.ticks >= learner.next_gate:
                learner.probe += 1
                result = score_bank(learner, "gate", gate_jobs(learner.stage, learner.probe, args.gate_pairs), "sampled")
                rival, minimum, max_timeout = GATES[learner.stage]
                passed = result["win"] >= minimum and result["timeouts"] <= max_timeout
                learner.passes = learner.passes + 1 if passed else 0
                learner.next_gate = learner.ticks + args.gate_every
                if learner.passes >= 2:
                    learner.stage += 1
                    learner.passes = 0
                log("gate", learner, rival=rival, passed=passed, consecutive=learner.passes, probe=learner.probe)
            if not stopping() and learner.ticks >= learner.next_eval:
                learner.save(args.output)
                if evaluate(learner):
                    learner.next_eval = (learner.ticks // args.eval_every + 1) * args.eval_every

        log("resumed" if resume else "started", pid=os.getpid(), stage_names=STAGES,
            source=str(resume.source) if resume else None, backend=args.rollout_backend)
        checkpoint()
        evaluate(None)
        for learner in lineages:
            if learner.ticks == 0 and learner.last_evaluation is None:
                evaluate(learner)
            scheduled(learner)
        checkpoint()
        while not stopping():
            active = [learner for learner in lineages if learner.ticks + MAX_FIGHT <= args.ticks]
            if not active:
                break
            learner = min(active, key=lambda x: x.ticks)
            peers = [other for other in lineages if other is not learner and other.stage == len(GATES)]
            peer = learner.rng.choice(peers) if peers and learner.stage == len(GATES) else None
            n = min(args.fights, (args.ticks - learner.ticks) // MAX_FIGHT)
            jobs = learner.jobs(n, peer.label if peer else None, tuple(history))
            labels = {job.rival for job in jobs}
            rivals = {"self": None}
            if peer:
                rivals[peer.label] = state_bytes(peer.actor.state_dict())
            rivals.update({label: history[label].read_bytes() for label in labels & history.keys()})
            begin = monotonic()
            native_profile = {}
            if args.rollout_backend == "native":
                native_profile = defaultdict(float)
                bouts = collect_native(args.native_library, learner.actor, jobs, frozen=frozen, opponents=rivals,
                                       width=args.width, profile=native_profile)
            else:
                bouts = collect(pool, state_bytes(learner.actor.state_dict()), jobs, opponents=rivals,
                                training=True, width=args.width)
            collection = monotonic()-begin
            steps = sum(b.row["ticks"] for b in bouts)
            if not 0 < steps <= args.ticks - learner.ticks:
                raise RuntimeError("training tick accounting failed")
            begin = monotonic()
            audit = []
            fit = update(learner.actor, learner.opt, learner.critic, learner.critic_opt,
                         [b for b in bouts if b.trajectory], None, seed=learner.seed+learner.updates,
                         optimizer_audit=audit)
            ppo = monotonic()-begin
            learner.ticks += steps
            learner.updates += 1
            learner.train_seconds += collection + ppo
            log("update", learner, rollout_ticks=steps, rollout_fights=n, collection_seconds=collection, ppo_seconds=ppo,
                rollout_ticks_per_second=steps/(collection+ppo), throughput=learner.ticks/learner.train_seconds,
                native_profile=native_profile, rivals=Counter(b.row["rival"] for b in bouts), result=metrics([b.row for b in bouts]),
                grad_norm=sum(x[0] for x in audit)/len(audit),
                clip_fraction=sum(x[2] for x in audit)/sum(x[4] for x in audit), **fit)

            save_due = learner.ticks >= learner.next_save
            if save_due:
                learner.next_save = (learner.ticks // args.checkpoint_every + 1) * args.checkpoint_every
                path = learner.save(args.output)
                if learner.stage == len(GATES):
                    # Checkpoints retain full optimizer state; keep compact immutable opponent copies.
                    label = f"{learner.label}@{learner.ticks}"
                    target = args.output / f"historical-{label}.pt"
                    durable_save(learner.actor.state_dict(), target)
                    history[label] = target
                    log("archived", learner, label=label, checkpoint=path.name, weights=target.name)

            scheduled(learner)
            if save_due:
                checkpoint()

        final = [str(learner.save(args.output)) for learner in lineages]
        if not stopping():
            for learner in lineages:
                if learner.last_evaluation != learner.ticks:
                    evaluate(learner)
        reason = ("signal" if interrupted else "STOP" if (args.output / "STOP").exists()
                  else "time" if monotonic()-start >= args.seconds else "ticks")
        log("finished", reason=reason, checkpoints=final, ticks_by_lineage={l.label: l.ticks for l in lineages})
        checkpoint()


if __name__ == "__main__":
    main()
