"""Run the bounded matched league architecture pilot using frozen quarter-rate D."""

import argparse
from dataclasses import replace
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
from learning.league_coordination import actors, references
from learning.league_coordination_probe import probe_bank
from learning.league_critic import PrivilegedCritic
from learning.league_critic_probe import initial_league
from learning.league_ppo_comparison import MATCHED, Candidate
from learning.league_sequence_ppo import Sequences, selected_log_probs, sequence_kl, update

SEEDS = (69161, 71437)
ARMS = {"A": (False, False), "B": (False, True), "C": (True, False), "D": (True, True)}
START = "Dquarter-55261"
ACTOR_LR = LR / 4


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


def parity_fixture(pool, template, temperatures, archive, weights, check):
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
    for name, arch in ARMS.items():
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
    rivals = references()

    def check():
        if monotonic() >= limit - 5:
            raise Deadline

    if args.verify_only:
        pool = Rollouts(WORKERS)
        try:
            print(json.dumps(parity_fixture(pool, template, temperatures, archive, weights, check)), flush=True)
        finally:
            pool.close()
        return

    critic_state = torch.load(args.probe / "pretrained.pt", weights_only=True, map_location="cpu")
    output = args.output
    output.mkdir(parents=True, exist_ok=False)
    log(output, "start", initializer=START, sha256=digest, seeds=SEEDS, architectures=ARMS, updates=args.updates,
        workers=WORKERS, actor_lr=ACTOR_LR, critic_lr=LR, budget_seconds=args.seconds, final_holdout=False)
    anchor = initialized(template, temperatures, False, False).eval().requires_grad_(False)
    frozen = policy_snapshot(anchor, temperatures)
    teacher = load_snapshot(initial_league()[0])
    candidates = []
    for seed in SEEDS:
        for name, architecture in ARMS.items():
            torch.manual_seed(seed)
            actor = initialized(template, temperatures, *architecture)
            critic = PrivilegedCritic(FEATURES)
            critic.load_state_dict(critic_state)
            candidates.append(Candidate(Arm(name, seed, 0., actor, torch.optim.Adam(actor.parameters(), lr=ACTOR_LR),
                                            Random(seed)), critic, torch.optim.Adam(critic.parameters(), lr=LR)))

    def save():
        for c in candidates:
            a = c.arm
            a.save(output, temperatures, architecture=a.model.architecture, condition=a.name, reward="terminal",
                   privileged_critic=c.critic.state_dict(), critic_optimizer=c.critic_optimizer.state_dict())

    panel, monitor, direct = evaluation_jobs()

    def endpoint(stream, snapshot, label, step):
        score(pool, stream, snapshot, panel, label, step, check)
        for name, rival in rivals.items():
            score(pool, stream, snapshot, direct, label, step, check, rival=rival, name=name)
            score(pool, stream, snapshot, direct, label, step, check, rival=rival, name=name, reverse=True)

    pool = Rollouts(WORKERS)
    matched, complete = 0, False
    try:
        errors = parity_fixture(pool, template, temperatures, archive, weights, check)
        log(output, "parity", maximum_joint_errors=errors)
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
            began = monotonic()
            endpoint(evaluations, frozen, START, 0)
            evaluation_seconds = monotonic() - began
            reserve = max(135., evaluation_seconds * 8.8 + 25.)
            duration = 0.
            for step in range(1, args.updates + 1):
                if (output / "STOP").exists() or monotonic() + reserve + duration >= limit:
                    break
                began = monotonic()
                for offset in (0, len(ARMS)):
                    match = None
                    for i in range(len(ARMS)):
                        c = candidates[offset + (i + step - 1) % len(ARMS)]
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
                                        a.seed * 1_000_003 + a.updates)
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
                if step == 50 and monotonic() + reserve + 30 < limit:
                    for c in candidates:
                        a = c.arm
                        score(pool, evaluations, policy_snapshot(a.model, temperatures), monitor, a.label,
                              matched, check, phase="monitor")
            save()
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
    parser.add_argument("--seconds", type=int, default=1770)
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.seconds <= 1800 or not 1 <= args.updates <= 100 or not (args.output or args.verify_only):
        parser.error("Use an output, at most 100 updates and an 1,800-second cap.")
    signal(SIGALRM, expired)
    alarm(args.seconds)
    try:
        run(args)
    finally:
        alarm(0)


if __name__ == "__main__":
    main()
