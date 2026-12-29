"""Run the bounded matched league architecture pilot using frozen quarter-rate D."""

import argparse
from dataclasses import replace
from hashlib import file_digest
import json
from pathlib import Path
from random import Random
from signal import SIGALRM, alarm, signal
from time import monotonic

import torch

from learning.bedwars_evolving_league import jobs_for, log
from learning.bedwars_league import COHORTS, WORKERS
from learning.bedwars_mixed import FINAL_SEED_BASE
from learning.bedwars_reward_study import Arm, Deadline, assert_return, expired, metrics
from learning.bedwars_rollout import Rollouts, load_snapshot, policy_snapshot
from learning.bedwars_train import FEATURES, LR, SIZES
from learning.league_actor_lr import evaluation_bank
from learning.league_architecture import LeagueActor
from learning.league_coordination import actors, direct_bank, references
from learning.league_coordination_probe import probe_bank
from learning.league_critic import PrivilegedCritic
from learning.league_critic_probe import initial_league
from learning.league_ppo_comparison import MATCHED, Candidate
from learning.league_sequence_ppo import Sequences, frozen_credit_diagnostics, selected_log_probs, sequence_kl, update
from learning.pilot import GAE

SEEDS = (69161, 71437)
ARMS = {"A": (False, False), "B": (False, True), "C": (True, False), "D": (True, True)}
START = "Dquarter-55261"
ACTOR_LR = LR / 4
CREDIT_SEEDS = (140273, 167519, 192743)
CREDIT_ESTIMATORS = {"A": GAE, "B": .99, "C": 1.}
REPLICATION_SEEDS = (81263, 85009, 89741)
REPLICATION_ARCHIVE = {
    "PriorIndependent": ("A-71437", "8ce9416ddd37a7e359a1e8f5d2f0d6b871a0d9fe0cd8c8c5bb58743201a497f8"),
    "PriorRecurrentAR": ("D-69161", "570e37f0d00b40b4b2ee4870c3b887061719a879c3e8c83be347c93f2fc77bba"),
}
COMPETITIVE_GATE = dict(min_direct_points=2., min_positive_seeds=2, interval_lower_above=0.,
                        min_novel_rival_points=0., min_vs_initializer_points=0.)



def initialized(template, temperatures, recurrent, conditional):
    actor = LeagueActor(SIZES, input_features=FEATURES, temperatures=temperatures,
                        recurrent=recurrent, conditional=conditional)
    result = actor.load_state_dict(template.state_dict(), strict=False)
    if result.unexpected_keys or any(not k.startswith(("memory.", "memory_out.", "prefix_adapters."))
                                     for k in result.missing_keys):
        raise ValueError("Starting actor differs from the frozen checkpoint architecture")
    return actor


def evaluation_jobs():
    script, monitor, _ = evaluation_bank()
    direct = tuple(probe_bank())
    banks = tuple(tuple(replace(j, seed=j.seed + 185_000) for j in group) for group in (script, monitor, direct))
    assert all(j.seed < FINAL_SEED_BASE for group in banks for j in group)
    return banks


def replication_jobs():
    scripts, monitor, _ = evaluation_jobs()
    # Keep two geometry seeds for every distance, armor and asymmetric latency cell.
    direct = tuple(replace(j, seed=j.seed + 270_000) for i, j in enumerate(direct_bank()) if (i // 2) % 4 < 2)
    result = (tuple(replace(j, seed=j.seed + 70_000) for j in scripts),
              tuple(replace(j, seed=j.seed + 70_000) for j in monitor), direct)
    assert all(j.seed < FINAL_SEED_BASE for group in result for j in group)
    return result


def credit_jobs():
    script, monitor, _ = replication_jobs()
    # A full distance/kit/RTT cross, plus a second seed in half the cells.
    direct = []
    for i, job in enumerate(direct_bank()):
        cell, revision = i // 8, (i // 2) % 4
        if revision == 0 or (revision == 1 and (cell // 4 + cell % 4) % 2 == 0):
            direct.append(replace(job, seed=job.seed + 334_000))
    banks = (tuple(replace(j, seed=j.seed + 45_000) for j in script),
             tuple(replace(j, seed=j.seed + 45_000) for j in monitor), tuple(direct))
    assert all(j.seed < FINAL_SEED_BASE for group in banks for j in group)
    return banks


def reuse_credit_controls(source, panel, direct, rivals, digest):
    """Return the previously completed initializer cells and paired variance probes."""
    with (source / "progress.jsonl").open() as stream:
        progress = [json.loads(line) for line in stream]
    manifest = next(row for row in progress if row["event"] == "start")
    if manifest["sha256"] != digest or manifest["actor_estimators"] != CREDIT_ESTIMATORS:
        raise ValueError("Frozen credit controls do not match the requested comparison")
    probes = [row for row in progress if row["event"] == "frozen_credit"]
    scripts = {(j.seed, j.side, j.rival) for j in panel}
    direct_keys = {(j.seed, j.side) for j in direct}
    found = {}
    with (source / "evaluation.jsonl").open() as stream:
        for line in stream:
            row = json.loads(line)
            if row["policy"] != START or row["update"] != 0:
                continue
            match = (row["seed"], row["side"])
            name = row["rival"]
            if (name in rivals and match in direct_keys) or (name is None and (*match, row["style"]) in scripts):
                key = (name, row["mode"], row["reversed"], *match, row["style"])
                if key in found:
                    raise ValueError("Duplicate frozen evaluation")
                found[key] = row
    if len(probes) != 4 or len(found) != 2 * len(panel) + 4 * len(rivals) * len(direct):
        raise ValueError("Incomplete frozen evaluation")
    return probes, tuple(found.values())


def replication_references():
    opponents = references()
    for name, (label, expected) in REPLICATION_ARCHIVE.items():
        path = Path("out/league-architecture-pilot-v1") / f"{label}-0100.pt"
        with path.open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError(f"Archived opponent changed: {path}")
        state = torch.load(path, map_location="cpu", weights_only=True)
        temperatures = state["temperatures"]
        recurrent, conditional = state["architecture"]
        actor = LeagueActor(SIZES, temperatures=temperatures, input_features=FEATURES,
                            recurrent=recurrent, conditional=conditional)
        actor.load_state_dict(state["policy"])
        opponents[name] = policy_snapshot(actor, temperatures)
    return opponents


def score(pool, stream, snapshot, jobs, label, step, check, *, rival=None, name=None, phase="endpoint", reverse=False):
    for sampled in (True, False):
        learner, opponent = (rival, snapshot) if reverse else (snapshot, rival)
        panel = tuple(replace(j, rival_sampled=sampled) for j in jobs) if rival else jobs
        rows = list(pool.evaluate(learner, panel, sampled, check, rival_snapshot=opponent))
        if len(rows) != len(jobs):
            raise AssertionError("incomplete evaluation")
        mode = "sampled" if sampled else "greedy"
        for row in rows:
            assert_return(row)
            stream.write(json.dumps(dict(row, policy=label, update=step, mode=mode, rival=name,
                                         phase=phase, reversed=reverse)) + "\n")
        stream.flush()
        print(json.dumps(dict(event="evaluation", policy=label, update=step, mode=mode, rival=name,
                              phase=phase, reversed=reverse, **metrics(rows))), flush=True)


def frozen_source():
    _, model, temperatures, digest = next(x for x in actors() if x[0] == START)
    return model, temperatures, digest


def parity_fixture(pool, template, temperatures, archive, weights, check, arms=ARMS):
    """Use identical real simulator episodes to validate network initialization and rollout likelihood."""
    def collect(model):
        return pool.collect(policy_snapshot(model, temperatures), Random(1643),
                            jobs_for(1643, 0, weights), None, check, cohorts=2, archived=archive,
                            with_critic=True)[0]

    reference = initialized(template, temperatures, False, False)
    bouts = collect(reference)
    steps = [d for b in bouts for d in b.trajectory]
    x = torch.tensor([d.features for d in steps])
    a = torch.tensor([d.choices for d in steps])
    sequence = Sequences(x, [len(b.trajectory) for b in bouts])
    original = template(x, None)[0].split(SIZES, -1)
    rng = torch.Generator().manual_seed(115)
    alternate = torch.stack([torch.randint(s, (len(x),), generator=rng) for s in SIZES], -1)
    errors = {}
    for name, arch in arms.items():
        model = initialized(template, temperatures, *arch)
        trials = collect(model)
        if [b.row for b in trials] != [b.row for b in bouts]:
            raise AssertionError("Architecture changed frozen-initializer outcomes")
        other = [d for b in trials for d in b.trajectory]
        if any(r.choices != d.choices or r.features != d.features for r, d in zip(steps, other, strict=True)):
            raise AssertionError("Architecture changed the initial sampled action stream")
        with torch.no_grad():
            state = sequence.encoded(model)
            for chosen in (a, alternate):
                conditioned = model.given(state, chosen)
                for actual, expected in zip(conditioned, original, strict=True):
                    torch.testing.assert_close(actual, expected, rtol=1e-6, atol=2e-6)
            parity = (selected_log_probs(model.given(state, a), a).sum(-1) -
                      torch.tensor([d.log_prob for d in other])).abs().max().item()
            if parity > .00005:
                raise AssertionError("Initial rollout-to-PPO likelihood mismatch")
            errors[name] = parity
    return errors


def run(args):
    start = monotonic()
    limit = start + args.seconds
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    template, temperatures, digest = frozen_source()
    _, archive, weights = initial_league()
    arms = {name: ARMS[name] for name in ("A", "B")} if args.replicate_ab else ARMS
    seeds = REPLICATION_SEEDS if args.replicate_ab else SEEDS
    if args.credit_assignment:
        arms = dict.fromkeys(CREDIT_ESTIMATORS, (False, False))
        seeds = CREDIT_SEEDS
        rivals = replication_references()
    else:
        rivals = replication_references() if args.replicate_ab else references()

    def check():
        if monotonic() >= limit - 5:
            raise Deadline

    if args.verify_only:
        pool = Rollouts(WORKERS)
        try:
            print(json.dumps(parity_fixture(pool, template, temperatures, archive, weights, check, arms)), flush=True)
        finally:
            pool.close()
        return

    critic_state = torch.load(args.probe / "pretrained.pt", weights_only=True, map_location="cpu")
    output = args.output
    output.mkdir(parents=True, exist_ok=False)
    log(output, "start", initializer=START, sha256=digest, seeds=seeds, architectures=arms, updates=args.updates,
        workers=WORKERS, actor_lr=ACTOR_LR, critic_lr=LR, budget_seconds=args.seconds, final_holdout=False,
        direct_rivals=list(rivals), competitive_gate=COMPETITIVE_GATE if args.replicate_ab else None,
        actor_estimators=CREDIT_ESTIMATORS if args.credit_assignment else None, critic_lambda=GAE,
        reused_baseline=str(args.reuse_credit_baseline) if args.reuse_credit_baseline else None)
    anchor = initialized(template, temperatures, False, False).eval().requires_grad_(False)
    frozen = policy_snapshot(anchor, temperatures)
    teacher = load_snapshot(initial_league()[0])
    candidates = []
    for seed in seeds:
        for name, architecture in arms.items():
            torch.manual_seed(seed)
            actor = initialized(template, temperatures, *architecture)
            critic = PrivilegedCritic(FEATURES)
            critic.load_state_dict(critic_state)
            candidates.append(Candidate(Arm(name, seed, 0., actor, torch.optim.Adam(actor.parameters(), lr=ACTOR_LR),
                                            Random(seed)), critic, torch.optim.Adam(critic.parameters(), lr=LR)))

    def save():
        for c in candidates:
            a = c.arm
            study = (dict(actor_lambda=CREDIT_ESTIMATORS[a.name], critic_lambda=GAE)
                     if args.credit_assignment else {})
            a.save(output, temperatures, architecture=a.model.architecture, condition=a.name, reward="terminal",
                   privileged_critic=c.critic.state_dict(), critic_optimizer=c.critic_optimizer.state_dict(), **study)

    panel, monitor, direct = evaluation_jobs()
    if args.replicate_ab:
        panel, monitor, direct = replication_jobs()
    elif args.credit_assignment:
        panel, monitor, direct = credit_jobs()
    reused = None
    if args.reuse_credit_baseline:
        panel = tuple(j for j in panel if j.seed % 2 == 0)
        monitor = tuple(j for j in monitor if j.seed % 2 == 0)
        direct = tuple(j for j in direct if j.seed % 4 == 0)
        reused = reuse_credit_controls(args.reuse_credit_baseline, panel, direct, rivals, digest)
    monitor_direct = tuple(j for i, j in enumerate(direct) if (i // 2) % 4 == (i // 8) % 4)


    def endpoint(stream, snapshot, label, step):
        score(pool, stream, snapshot, panel, label, step, check)
        for name, rival in rivals.items():
            score(pool, stream, snapshot, direct, label, step, check, rival=rival, name=name)
            score(pool, stream, snapshot, direct, label, step, check, rival=rival, name=name, reverse=True)

    pool = Rollouts(WORKERS)
    matched, complete = 0, False
    try:
        errors = parity_fixture(pool, template, temperatures, archive, weights, check, arms)
        log(output, "parity", maximum_joint_errors=errors)
        if reused:
            for row in reused[0]:
                log(output, "frozen_credit", seed=row["seed"], estimates=row["estimates"])
        elif args.credit_assignment:
            probe_actor = initialized(template, temperatures, False, False)
            probe_critic = PrivilegedCritic(FEATURES)
            probe_critic.load_state_dict(critic_state)
            for seed in (830016, 830141, 831185, 831269):
                bouts, _ = pool.collect(frozen, Random(seed), jobs_for(seed, 0, weights), None,
                                        check, cohorts=COHORTS, archived=archive, with_critic=True)
                log(output, "frozen_credit", seed=seed,
                    estimates=frozen_credit_diagnostics(probe_actor, probe_critic, bouts, CREDIT_ESTIMATORS))
        # Independent frozen actor trajectories preserve the temporal context for drift measurement.
        bank, _ = pool.collect(frozen, Random(727221), jobs_for(727221, 0, weights), None,
                               check, cohorts=4, archived=archive)
        bank_paths = [b.trajectory for b in bank]
        bank_choices = torch.tensor([d.choices for ds in bank_paths for d in ds])
        bank_inputs = Sequences(torch.tensor([d.features for ds in bank_paths for d in ds]),
                                [len(ds) for ds in bank_paths])
        with ((output / "evaluation.jsonl").open("w") as evaluations,
              (output / "diagnostics.jsonl").open("w", buffering=1) as diagnostics,
              (output / "training.jsonl").open("w", buffering=1) as stream):
            if reused:
                for row in reused[1]:
                    evaluations.write(json.dumps(row) + "\n")
                evaluations.flush()
                reserve = 640.
            else:
                began = monotonic()
                endpoint(evaluations, frozen, START, 0)
                evaluation_seconds = monotonic() - began
                reserve = max(135., evaluation_seconds * (len(candidates) + .8) + 25.)
            log(output, "evaluation_budget", reserve_seconds=reserve,
                scripted=len(panel), direct=len(direct), rivals=len(rivals))
            duration = 0.
            for step in range(1, args.updates + 1):
                if (output / "STOP").exists() or monotonic() + reserve + duration >= limit:
                    break
                began = monotonic()
                for offset in range(0, len(candidates), len(arms)):
                    match = None
                    for i in range(len(arms)):
                        c = candidates[offset + (i + step - 1) % len(arms)]
                        a = c.arm
                        before = monotonic()
                        bouts, _ = pool.collect(policy_snapshot(a.model, temperatures), a.rng,
                                                jobs_for(a.seed, a.updates, weights), None, check,
                                                cohorts=COHORTS, archived=archive, with_critic=True)
                        collected = monotonic()
                        rows = [b.row for b in bouts]
                        comparison = {r["seed"]: tuple(r[k] for k in MATCHED) for r in rows}
                        if match is not None and comparison != match:
                            raise AssertionError("Scenario stream changed between architectures")
                        match = comparison
                        for b in bouts:
                            assert_return(b.row, [d.reward for d in b.trajectory])
                        result = update(a.model, a.optimizer, c.critic, c.critic_optimizer, bouts, teacher,
                                        a.seed * 1_000_003 + a.updates,
                                        actor_lambda=CREDIT_ESTIMATORS[a.name] if args.credit_assignment else GAE,
                                        credit_audit=args.credit_assignment,
                                        agreement_audit=args.credit_assignment and (step == 1 or step % 5 == 0))
                        optimized = monotonic()
                        a.updates += 1
                        for row in rows:
                            stream.write(json.dumps(dict(row, arm=a.label, update=a.updates)) + "\n")
                        result.update(label=a.label, update=a.updates, collect=collected - before,
                                      optimize=optimized - collected, ticks=sum(b.ticks for b in bouts), **metrics(rows))
                        if step % 10 == 0:
                            result["drift"] = sequence_kl(a.model, anchor, bank_inputs, bank_choices)
                        diagnostics.write(json.dumps(result) + "\n")
                matched = step
                duration = max(duration * .95, monotonic() - began)
                if step % 10 == 0:
                    save()
                    log(output, "checkpoint", updates=matched, seconds=round(monotonic() - start, 2))
                if step == 50 and monotonic() + reserve + (75 if args.replicate_ab else 45 if args.credit_assignment else 30) < limit:
                    for c in candidates:
                        a = c.arm
                        snap = policy_snapshot(a.model, temperatures)
                        score(pool, evaluations, snap, monitor, a.label, matched, check, phase="monitor")
                        if args.replicate_ab or (args.credit_assignment and not reused):
                            midpoint = monitor_direct
                            if args.credit_assignment:
                                midpoint = tuple(j for i, j in enumerate(monitor_direct) if (i // 2) % 2 == 0)
                            for name, rival in rivals.items():
                                score(pool, evaluations, snap, midpoint, a.label, matched, check,
                                      phase="monitor", rival=rival, name=name)
                                score(pool, evaluations, snap, midpoint, a.label, matched, check,
                                      phase="monitor", rival=rival, name=name, reverse=True)
            save()
            if matched == 0:
                raise Deadline
            for c in candidates:
                a = c.arm
                log(output, "endpoint_kl", label=a.label, update=matched,
                    **sequence_kl(a.model, anchor, bank_inputs, bank_choices))
                endpoint(evaluations, policy_snapshot(a.model, temperatures), a.label, matched)
        complete = True
    except Deadline:
        if all(c.arm.updates == matched for c in candidates):
            save()
    finally:
        pool.close()
        log(output, "done", matched=matched, evaluations_complete=complete, seconds=round(monotonic() - start, 2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--updates", type=int, default=100)
    parser.add_argument("--seconds", type=int)
    parser.add_argument("--verify-only", action="store_true")
    study = parser.add_mutually_exclusive_group()
    study.add_argument("--replicate-ab", action="store_true", help="Use the three fresh A/B replication seeds")
    study.add_argument("--credit-assignment", action="store_true", help="Compare actor GAE .95/.99 and Monte Carlo")
    parser.add_argument("--reuse-credit-baseline", type=Path, help="Reuse verified credit controls with a smaller endpoint")
    args = parser.parse_args()
    if args.reuse_credit_baseline and not args.credit_assignment:
        parser.error("A reusable credit baseline requires --credit-assignment.")
    if args.seconds is None:
        args.seconds = 1170 if args.replicate_ab else 1465 if args.credit_assignment else 1770
    max_seconds = 1200 if args.replicate_ab else 1500 if args.credit_assignment else 1800
    if not 1 <= args.seconds <= max_seconds or not 1 <= args.updates <= 100 or not (args.output or args.verify_only):
        parser.error(f"Use an output, at most 100 updates and a {max_seconds}-second cap.")
    signal(SIGALRM, expired)
    alarm(args.seconds)
    try:
        run(args)
    finally:
        alarm(0)


if __name__ == "__main__":
    main()
