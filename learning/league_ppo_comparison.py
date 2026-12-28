"""Matched audit of balanced PPO, a separate critic, and selective policy retention."""

import argparse
from collections import defaultdict
from dataclasses import dataclass
from io import BytesIO
import json
from pathlib import Path
from random import Random
from signal import SIGALRM, alarm, signal
from statistics import mean
from time import monotonic

import torch

from learning.bedwars_evolving_league import development, jobs_for, log
from learning.bedwars_league import COHORTS, WORKERS, evaluate
from learning.bedwars_mixed import FINAL_SEED_BASE
from learning.bedwars_reward_study import Arm, Deadline, assert_return, expired, metrics
from learning.bedwars_rollout import Rollouts, load_snapshot, policy_snapshot
from learning.bedwars_train import FEATURES, LR
from learning.curriculum_env import HEADS
from learning.league_critic import PrivilegedCritic
from learning.league_critic_probe import initial_league
from learning.pilot import GAE, lambda_returns, optimize

SEEDS = (33013, 39727)
ARMS = ("A", "B", "C", "D")
MATCHED = ("seed", "side", "stratum", "style", "band", "armor", "armor_points", "weapons", "rtt",
           "starting_health")


@dataclass
class Candidate:
    arm: Arm
    critic: PrivilegedCritic | None
    critic_optimizer: torch.optim.Optimizer | None

    def save(self, output, temperatures):
        extra = {}
        if self.critic is not None:
            extra = dict(privileged_critic=self.critic.state_dict(), critic_optimizer=self.critic_optimizer.state_dict())
        self.arm.save(output, temperatures, condition=self.arm.name, **extra)


def retention(teacher, rows):
    def loss(x, logits):
        with torch.no_grad():
            reference, _, _ = teacher(x, None)
        mask = x[:, 0] <= 1.  # within four visible blocks
        terms = []
        for old, new in zip(reference.split(teacher.heads, -1), logits.split(teacher.heads, -1)):
            if len(terms) == len(HEADS):
                break
            lp = old.log_softmax(-1)
            p = lp.exp()
            terms.append((p * (lp - new.log_softmax(-1))).sum(-1) * (p.amax(-1) >= .8) * mask)
        return .03 * torch.stack(terms).mean()
    return [r["stratum"] == "rehearsal" for r in rows], loss


def value_metrics(values, target):
    error = values - target
    variance = target.var(unbiased=False).item()
    return dict(bias=error.mean().item(), rmse=error.square().mean().sqrt().item(),
                r2=1 - error.square().mean().item() / variance if variance else None,
                outside=(values.abs() > 1).float().mean().item())


def gradients(policy, bouts):
    """Cosine between policy-only gradients from independently seeded halves of this rollout."""
    steps = [s for bout in bouts for s in bout.trajectory]
    x = torch.tensor([s.features for s in steps])
    actions = torch.tensor([s.choices for s in steps])
    a = torch.tensor([v for b in bouts for v in lambda_returns(b.trajectory, 1., GAE)])
    a = (a - a.mean()) / a.std(unbiased=False).clamp_min(1e-6)
    logits, _, _ = policy(x, None)
    log_prob = sum(h.log_softmax(-1).gather(1, actions[:, i:i+1]).flatten()
                   for i, h in enumerate(logits.split(policy.heads, -1)))
    ordered = sorted(bouts, key=lambda b: b.row["seed"])
    split = {b.row["seed"] for b in ordered[::2]}
    mask = torch.tensor([b.row["seed"] in split for b in bouts for _ in b.trajectory])
    parameters = (*policy.encoder.parameters(), *policy.logits.parameters())
    vectors = []
    for bits in (mask, ~mask):
        loss = -(a[bits] * log_prob[bits]).mean()
        gradients_ = torch.autograd.grad(loss, parameters, retain_graph=bits is mask)
        vectors.append(torch.cat([g.flatten() for g in gradients_]))
    return dict(cosine=torch.nn.functional.cosine_similarity(*vectors, dim=0).item(),
                norms=[v.norm().item() for v in vectors])


@torch.no_grad()
def critic_values(candidate, bouts):
    all_steps = [s for b in bouts for s in b.trajectory]
    if candidate.critic is not None:
        x = torch.tensor([s.features for s in all_steps])
        extra = torch.tensor([value for b in bouts for value in b.critic_inputs])
        estimates = candidate.critic(x, extra)
        for s, val in zip(all_steps, estimates.tolist(), strict=True):
            s.value = val
    else:
        estimates = torch.tensor([s.value for s in all_steps])
    target = torch.tensor([b.row["reward"] for b in bouts for _ in b.trajectory])
    return value_metrics(estimates, target)


def policy_kl(old, new):
    """KL over each independent categorical action head for a fixed observation bank."""
    kls = []
    for x, y in zip(old, new, strict=True):
        lp = x.log_softmax(-1)
        kls.append((lp.exp() * (lp - y.log_softmax(-1))).sum(-1).mean().item())
    return dict(joint=sum(kls), heads=kls)


@torch.no_grad()
def drift(policy, anchor, bank):
    visible = bank["visible"]
    return policy_kl(anchor(visible, None)[0].split(anchor.heads, -1),
                     policy(visible, None)[0].split(policy.heads, -1))


def train(candidate, pool, archive, weights, temperatures, anchor, bank, check, stream, diagnostics, *,
          keep_retention=None, step_bank=None):
    arm = candidate.arm
    bouts, _ = pool.collect(policy_snapshot(arm.model, temperatures), arm.rng,
                           jobs_for(arm.seed, arm.updates, weights), None, check, cohorts=COHORTS,
                           archived=archive, with_critic=candidate.critic is not None)
    rows = [b.row for b in bouts]
    for b in bouts:
        assert_return(b.row, [s.reward for s in b.trajectory])
    calibration = critic_values(candidate, bouts)
    detailed = arm.updates % 10 == 0
    audit = defaultdict(list) if detailed else None
    agreement = gradients(arm.model, bouts) if detailed else None
    privileged = ((candidate.critic, candidate.critic_optimizer, [b.critic_inputs for b in bouts])
                  if candidate.critic is not None else None)
    if step_bank is not None:
        with torch.no_grad():
            previous = arm.model(step_bank, None)[0].split(arm.model.heads, -1)
    if keep_retention is None:
        keep_retention = arm.name == "D"
    with torch.random.fork_rng(devices=[]):
        torch.manual_seed(arm.seed * 1_000_003 + arm.updates)
        optimize(arm.model, arm.optimizer, [b.trajectory for b in bouts], gamma=1., gae_lambda=GAE,
                 entropy_weight=.004, balance_feedforward=arm.name != "A", privileged=privileged,
                 retention=retention(anchor, rows) if keep_retention else None, audit=audit)
    arm.updates += 1
    for row in rows:
        stream.write(json.dumps(dict(row, arm=arm.label, update=arm.updates)) + "\n")
    result = dict(arm=arm.label, update=arm.updates, calibration=calibration, **metrics(rows))
    if step_bank is not None:
        with torch.no_grad():
            current = arm.model(step_bank, None)[0].split(arm.model.heads, -1)
            result["step_kl"] = policy_kl(previous, current)
    if detailed:
        result.update(agreement=agreement, drift=drift(arm.model, anchor, bank),
                      optimizer={k: [min(v), mean(v), max(v)] for k, v in audit.items()})
    diagnostics.write(json.dumps(result) + "\n")
    return {r["seed"]: tuple(r[key] for key in MATCHED) for r in rows}


def evaluation_panel():
    # Refresh the public development seeds. No access to the promotion bank.
    from dataclasses import replace

    jobs = tuple(development())
    assert all(j.seed + 95_000 < FINAL_SEED_BASE for j in jobs)
    return tuple(replace(j, seed=j.seed + 95_000) for j in jobs)


def run(args):
    start = monotonic()
    limit = start + args.seconds
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    init, archive, weights = initial_league()
    anchor = load_snapshot(init)
    _, _, temperatures, _ = torch.load(BytesIO(init), weights_only=True, map_location="cpu")
    pretrained = torch.load(args.probe / "pretrained.pt", weights_only=True, map_location="cpu")
    bank = torch.load(args.probe / "diagnostic_bank.pt", weights_only=True, map_location="cpu")
    output = args.output
    output.mkdir(parents=True, exist_ok=False)
    log(output, "start", seeds=SEEDS, arms=ARMS, updates=args.updates, seconds=args.seconds, workers=WORKERS,
        probe=str(args.probe), final_promotion_holdout=False, gamma=1., gae=GAE, current_selfplay=.25)
    candidates = []
    for seed in SEEDS:
        for name in ARMS:
            model = load_snapshot(init).requires_grad_(True)
            arm = Arm(name, seed, 0., model, torch.optim.Adam(model.parameters(), lr=LR), Random(seed))
            critic = critic_optimizer = None
            if name in ("C", "D"):
                critic = PrivilegedCritic(FEATURES)
                critic.load_state_dict(pretrained)
                critic_optimizer = torch.optim.Adam(critic.parameters(), lr=LR)
            candidates.append(Candidate(arm, critic, critic_optimizer))

    def check():
        if monotonic() >= limit - 4:
            raise Deadline

    def save():
        for c in candidates:
            c.save(output, temperatures)

    pool = Rollouts(WORKERS)
    matched = 0
    complete = False
    jobs = evaluation_panel()
    try:
        before = monotonic()
        evaluate(pool, output, init, "B-73907", jobs, check, update=0)
        evaluation_seconds = monotonic() - before
        reserve = max(60., evaluation_seconds * 9 + 12)
        duration = 0.
        with ((output / "training.jsonl").open("w", buffering=1) as stream,
              (output / "diagnostics.jsonl").open("w", buffering=1) as diagnostics):
            for step in range(1, args.updates + 1):
                if (output / "STOP").exists() or monotonic() + reserve + duration >= limit:
                    break
                started = monotonic()
                for offset in (0, len(ARMS)):
                    ordered = [candidates[offset + (i + step - 1) % len(ARMS)] for i in range(len(ARMS))]
                    matches = [train(c, pool, archive, weights, temperatures, anchor, bank, check, stream, diagnostics)
                               for c in ordered]
                    if not all(m == matches[0] for m in matches):
                        raise AssertionError("scenario streams diverged between arms")
                matched = step
                duration = max(duration * .95, monotonic() - started)
                if step % 25 == 0:
                    save()
                    log(output, "checkpoint", updates=step, seconds=round(monotonic() - start, 2))
                if step in (100, 200) and monotonic() + reserve + 40 < limit:
                    subset = tuple(j for j in jobs if j.seed % 4 == 0)
                    for c in candidates:
                        evaluate(pool, output, policy_snapshot(c.arm.model, temperatures), c.arm.label, subset,
                                 check, update=step)
        save()
        for c in candidates:
            evaluate(pool, output, policy_snapshot(c.arm.model, temperatures), c.arm.label, jobs, check, update=matched)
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
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--seconds", default=1740, type=int)
    parser.add_argument("--updates", default=300, type=int)
    args = parser.parse_args()
    if not 1 <= args.seconds <= 1800 or not 1 <= args.updates <= 300:
        parser.error("Keep this comparison within 1800 seconds and 300 updates per arm.")
    signal(SIGALRM, expired)
    alarm(args.seconds)
    try:
        run(args)
    finally:
        alarm(0)


if __name__ == "__main__":
    main()
