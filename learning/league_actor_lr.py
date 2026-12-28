"""Matched configuration-D actor learning rates with frozen-reference and head-temperature probes."""

import argparse
from dataclasses import replace
from io import BytesIO
import json
from pathlib import Path
from random import Random
from signal import SIGALRM, alarm, signal
from time import monotonic

import torch

from learning.bedwars_evolving_league import checkpoint_catalog, development, log, sparring
from learning.bedwars_league import WORKERS
from learning.bedwars_league_equipment import verified_snapshot
from learning.bedwars_mixed import FINAL_SEED_BASE
from learning.bedwars_reward_study import Arm, Deadline, assert_return, expired, metrics
from learning.bedwars_rollout import Rollouts, load_snapshot, policy_snapshot
from learning.bedwars_space import ACTION_NAMES
from learning.bedwars_train import FEATURES, LR
from learning.league_critic import PrivilegedCritic
from learning.league_critic_probe import initial_league
from learning.league_ppo_comparison import Candidate, drift, train

SEEDS = (55261, 59473)
RATES = {"Dfull": LR, "Dhalf": LR / 2, "Dquarter": LR / 4}
REFERENCE = ("B-73907", "FrozenV3", "FrozenApproach")
COOL = .55


def evaluation_bank():
    jobs = tuple(development())
    # Keep all 96 cases per anchor. Keep half of the crossed jobs in each opponent,
    # armor, and distance group. Different parity by group preserves all four RTT cells.
    panel = []
    for pair_index, (one, two) in enumerate(zip(jobs[::2], jobs[1::2], strict=True)):
        if one.stratum == "crossed" and pair_index % 2 != (pair_index // 4) % 2:
            continue
        panel.extend(replace(j, seed=j.seed + 190_000) for j in (one, two))
    subset = tuple(j for pair_index, pair in enumerate(zip(panel[::2], panel[1::2], strict=True))
                   if pair_index % 4 == (pair_index // 4) % 4 for j in pair)
    direct = tuple(replace(j, seed=j.seed + 180_000) for j in sparring(0, final=True))
    assert all(j.seed < FINAL_SEED_BASE for j in (*panel, *direct))
    assert not ({j.seed for j in panel} & {j.seed for j in direct})
    return tuple(panel), subset, direct


def tempered(temperatures, scale, head=None):
    """Scale existing temperatures, preserving the trained per-head ratios."""
    return tuple(t * scale if head is None or head == i else t for i, t in enumerate(temperatures))


def scored(pool, file, snapshot, label, update, jobs, sampled, mode, check, *, opponent=None,
           rival=None, head=None, summarize=True):
    # Rival inference is held fixed at its native sampled distribution for both stochastic modes.
    mode_jobs = tuple(replace(j, rival_sampled=sampled) for j in jobs) if rival else jobs
    rows = list(pool.evaluate(snapshot, mode_jobs, sampled, check, rival_snapshot=rival))
    if len(rows) != len(jobs):
        raise AssertionError("incomplete evaluation")
    for r in rows:
        assert_return(r)
        file.write(json.dumps(dict(r, policy=label, mode=mode, update=update, rival_policy=opponent,
                                   cooled_head=head)) + "\n")
    file.flush()
    if summarize:
        print(json.dumps(dict(event="evaluation", label=label, update=update, mode=mode, rival=opponent,
                              head=head, **metrics(rows))), flush=True)


def evaluate_actor(pool, file, model, label, update, temperatures, panel, subset, direct, rivals, check, *,
                   head_probe=True):
    snapshots = {"sampled": policy_snapshot(model, temperatures),
                 "cool": policy_snapshot(model, tempered(temperatures, COOL))}
    snapshots["greedy"] = snapshots["sampled"]
    for mode, snapshot in snapshots.items():
        sampled = mode != "greedy"
        scored(pool, file, snapshot, label, update, panel, sampled, mode, check)
        for name, rival in rivals.items():
            scored(pool, file, snapshot, label, update, direct, sampled, mode, check, opponent=name, rival=rival)
    if head_probe:
        for i, head in enumerate(ACTION_NAMES):
            snap = policy_snapshot(model, tempered(temperatures, COOL, i))
            scored(pool, file, snap, label, update, subset, True, "head", check, head=head)


def run(args):
    start = monotonic()
    limit = start + args.seconds
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    init, archive, weights = initial_league()
    teacher = load_snapshot(init)
    _, _, temperatures, _ = torch.load(BytesIO(init), weights_only=True, map_location="cpu")
    pretrained = torch.load(args.probe / "pretrained.pt", weights_only=True, map_location="cpu")
    bank = torch.load(args.probe / "diagnostic_bank.pt", weights_only=True, map_location="cpu")
    selected = torch.randperm(len(bank["visible"]), generator=torch.Generator().manual_seed(7169))[:512]
    step_bank = bank["visible"][selected]
    catalog = checkpoint_catalog()
    rivals = {name: verified_snapshot(*catalog[name][:4]) for name in REFERENCE}
    panel, subset, direct = evaluation_bank()

    candidates = []
    for seed in SEEDS:
        for name, lr in RATES.items():
            model = load_snapshot(init).requires_grad_(True)
            arm = Arm(name, seed, 0., model, torch.optim.Adam(model.parameters(), lr=lr), Random(seed))
            critic = PrivilegedCritic(FEATURES)
            critic.load_state_dict(pretrained)
            candidates.append(Candidate(arm, critic, torch.optim.Adam(critic.parameters(), lr=LR)))

    output = args.output
    output.mkdir(parents=True, exist_ok=False)
    log(output, "start", seeds=SEEDS, rates=RATES, critic_lr=LR, updates=args.updates, seconds=args.seconds,
        workers=WORKERS, probe=str(args.probe), final_promotion_holdout=False, gamma=1., current_selfplay=.25,
        panel=len(panel), head_panel=len(subset), direct=len(direct), temperature_scale=COOL)

    def check():
        if monotonic() >= limit - 4:
            raise Deadline

    def save():
        for c in candidates:
            c.save(output, temperatures)

    pool = Rollouts(WORKERS)
    matched = 0
    complete = False
    try:
        with (output / "evaluation.jsonl").open("w") as eval_file:
            before = monotonic()
            evaluate_actor(pool, eval_file, teacher, "B-73907", 0, temperatures, panel, subset, direct, rivals, check)
            reserve = max(125., (monotonic() - before) * 7.3 + 16.)
            duration = 0.
            with ((output / "training.jsonl").open("w", buffering=1) as stream,
                  (output / "diagnostics.jsonl").open("w", buffering=1) as diagnostics):
                for step in range(1, args.updates + 1):
                    if (output / "STOP").exists() or monotonic() + reserve + duration >= limit:
                        break
                    began = monotonic()
                    for offset in (0, len(RATES)):
                        ordered = [candidates[offset + (i + step - 1) % len(RATES)] for i in range(len(RATES))]
                        matches = [train(c, pool, archive, weights, temperatures, teacher, bank, check, stream,
                                         diagnostics, keep_retention=True, step_bank=step_bank) for c in ordered]
                        if not all(m == matches[0] for m in matches):
                            raise AssertionError("scenario streams diverged between learning rates")
                    matched = step
                    duration = max(duration * .95, monotonic() - began)
                    if step % 25 == 0:
                        save()
                        log(output, "checkpoint", updates=step, seconds=round(monotonic() - start, 2))
                    if step in (100, 200) and monotonic() + reserve + 25 < limit:
                        for c in candidates:
                            scored(pool, eval_file, policy_snapshot(c.arm.model, temperatures), c.arm.label, step,
                                   subset, True, "monitor", check)
            save()
            for c in candidates:
                actor = c.arm
                log(output, "endpoint_kl", label=actor.label, update=matched, **drift(actor.model, teacher, bank))
                evaluate_actor(pool, eval_file, actor.model, actor.label, matched, temperatures, panel, subset, direct,
                               rivals, check)
        complete = True
    except Deadline:
        if all(c.arm.updates == matched for c in candidates):
            save()
    finally:
        pool.close()
        log(output, "done", matched=matched, evaluations_complete=complete, seconds=round(monotonic() - start, 2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seconds", default=1195, type=int)
    parser.add_argument("--updates", default=250, type=int)
    args = parser.parse_args()
    if not 1 <= args.seconds <= 1200 or not 1 <= args.updates <= 299:
        parser.error("Use at most 1,200 seconds and stay before the first historical refresh at 300 updates.")
    signal(SIGALRM, expired)
    alarm(args.seconds)
    try:
        run(args)
    finally:
        alarm(0)


if __name__ == "__main__":
    main()
