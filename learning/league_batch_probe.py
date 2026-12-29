"""Measure frozen PPO's pre-clip actor gradient at several rollout sizes."""

import argparse
from collections import Counter
from dataclasses import dataclass
import hashlib
from itertools import islice
import json
from pathlib import Path
from random import Random
from time import monotonic

import torch

from learning.bedwars_rollout import Rollouts, load_snapshot, policy_snapshot
from learning.bedwars_train import FEATURES
from learning.league_architecture_pilot import initialized
from learning.league_coordination import actors, references
from learning.league_critic import PrivilegedCritic
from learning.league_exploiter_jobs import BATCH_SIZES, TARGET, bouts, collect_jobs
from learning.league_sequence_ppo import credit_vectors, selected_log_probs
from learning.pilot import GAE


@dataclass
class Moments:
    weighted: torch.Tensor | None = None
    unweighted: torch.Tensor | None = None
    n: int = 0
    sum: float = 0.
    square_sum: float = 0.
    parity: float = 0.

    def add(self, actor, critic, games):
        steps = [d for b in games for d in b.trajectory]
        x = torch.tensor([d.features for d in steps])
        choices = torch.tensor([d.choices for d in steps])
        stored = torch.tensor([d.log_prob for d in steps])
        params = (*actor.encoder.parameters(), *actor.logits.parameters())
        with torch.no_grad():
            previous = critic(x, torch.tensor([row for b in games for row in b.critic_inputs]))
            for step, value in zip(steps, previous.tolist(), strict=True):
                step.value = value
            a, _ = credit_vectors([b.trajectory for b in games], previous, GAE)

        logp = selected_log_probs(actor.given(actor.encode_sequence(x)[0], choices), choices).sum(-1)
        error = (logp.detach() - stored).abs().max().item()
        self.parity = max(self.parity, error)
        if error > 5e-5:
            raise AssertionError(f"Rollout likelihood disagrees with frozen learner: {error}")
        # Corrected PPO starts near ratio one, inside its clipping band.
        ratio = (logp - stored).exp()
        g1 = torch.autograd.grad(-(ratio * a).sum(), params, retain_graph=True)
        g0 = torch.autograd.grad(-ratio.sum(), params)
        g1 = torch.cat([g.flatten().double() for g in g1])
        g0 = torch.cat([g.flatten().double() for g in g0])
        self.weighted = g1 if self.weighted is None else self.weighted + g1
        self.unweighted = g0 if self.unweighted is None else self.unweighted + g0
        self.n += len(steps)
        self.sum += a.double().sum().item()
        self.square_sum += a.double().square().sum().item()

    def gradient(self):
        mean = self.sum / self.n
        sd = max(1e-6, (max(0., self.square_sum / self.n - mean * mean)) ** .5)
        return (self.weighted - mean * self.unweighted) / (self.n * sd)


def split_gradient(actor, gradient):
    shared = sum(p.numel() for p in actor.encoder.parameters())
    rows = actor.logits.weight.numel()
    weights = gradient[shared:shared + rows].reshape_as(actor.logits.weight)
    bias = gradient[shared + rows:]
    return dict(actor=gradient, encoder=gradient[:shared],
                heads=[torch.cat([w.flatten(), b]) for w, b in zip(weights.split(actor.heads),
                                                                  bias.split(actor.heads), strict=True)])


def run(args):
    start = monotonic()
    _, base, temperatures, digest = next(x for x in actors() if x[0] == TARGET)
    actor = initialized(base, temperatures, False, False)
    frozen = policy_snapshot(actor, temperatures)
    initial_weights = {name: value.detach().clone() for name, value in actor.state_dict().items()}
    opponent = references()[TARGET]
    critic = PrivilegedCritic(FEATURES)
    path = args.probe / "pretrained.pt"
    critic.load_state_dict(torch.load(path, map_location="cpu", weights_only=True))
    args.output.mkdir(parents=True, exist_ok=False)
    manifest = dict(policy=TARGET, sha256=digest, critic_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                    seeds=args.seeds, sizes=BATCH_SIZES, gamma=1., gae=GAE, updates=0, final_holdout=False,
                    workers=args.workers, distribution="balanced_16")
    (args.output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    pool = Rollouts(args.workers)
    try:
        with (args.output / "batches.jsonl").open("w", buffering=1) as stream:
            for seed in args.seeds:
                jobs = bouts(Random(seed))
                moments = Moments()
                total = ticks = 0
                counts = Counter()
                for size in BATCH_SIZES:
                    while total < size:
                        count = min(96, size - total)
                        games = collect_jobs(pool, frozen, islice(jobs, count), opponent, lambda: None)
                        moments.add(actor, critic, games)
                        ticks += sum(b.ticks for b in games)
                        for b in games:
                            counts[b.row["band"]] += 1
                            counts["wins"] += int(b.row["win"])
                            counts["timeouts"] += int(b.row["timeout"])
                        total += count
                    filename = f"gradient-{seed}-{size}.pt"
                    vector = split_gradient(actor, moments.gradient())
                    torch.save(vector, args.output / filename)
                    row = dict(seed=seed, fights=size, decisions=moments.n, ticks=ticks, counts=dict(counts),
                               parity=moments.parity, filename=filename, seconds=round(monotonic() - start, 2))
                    stream.write(json.dumps(row) + "\n")
                    print(json.dumps(row), flush=True)
    finally:
        pool.close()
    if any(not torch.equal(value, initial_weights[name]) for name, value in actor.state_dict().items()):
        raise AssertionError("Frozen actor changed during gradient probe")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--probe", type=Path, default=Path("out/critic-probe-independent-v1"))
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--seeds", type=int, nargs="+", default=(254341, 260987, 271183, 284591, 298421, 310819))
    args = p.parse_args()
    if len(args.seeds) < 2 or len(set(args.seeds)) != len(args.seeds):
        p.error("Provide at least two distinct batch seeds")
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    run(args)


if __name__ == "__main__":
    main()
