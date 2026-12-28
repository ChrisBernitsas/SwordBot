"""Verify privileged league value inputs on independent frozen-policy fights."""

import argparse
import json
from pathlib import Path
from random import Random
from time import monotonic

import torch

from learning.bedwars_evolving_league import INITIAL, SOURCE, checkpoint_catalog, jobs_for
from learning.bedwars_league_equipment import verified_snapshot
from learning.bedwars_rollout import Rollouts
from learning.bedwars_train import FEATURES
from learning.league_archive import historical_weights, matrix_results
from learning.league_critic import PrivilegedCritic

PROBE_SEED = 118_087
VARIANTS = {"visible": (), "time": (2,), "health": (0, 1), "both": (0, 1, 2), "shuffled_health": (0, 1, 2)}


def initial_league():
    catalog = checkpoint_catalog()
    pinned = {label: verified_snapshot(*entry[:4]) for label, entry in catalog.items()}
    archive = {name: data for name, data in pinned.items() if name != INITIAL}
    with (SOURCE / "evaluation.jsonl").open() as stream:
        ratings = matrix_results(map(json.loads, stream), INITIAL, archive)
    return pinned[INITIAL], archive, historical_weights(archive, ratings)


def fit(x, extra, target, epochs):
    torch.manual_seed(1453)
    model = PrivilegedCritic(FEATURES, extra.shape[1])
    joined = torch.cat((x, extra), dim=-1)
    model.center.copy_(joined.mean(0))
    model.scale.copy_(joined.std(0).clamp_min(.05))
    optimizer = torch.optim.Adam(model.parameters(), lr=.001, weight_decay=1e-5)
    for _ in range(epochs):
        for ids in torch.randperm(len(x)).split(512):
            loss = (model(x[ids], extra[ids]) - target[ids]).square().mean()
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
    return model


def panel(episodes, *, stride, seed):
    rng = Random(seed)
    xs, extras, outcomes, predicted, owners = [], [], [], [], []
    fake = []
    order = list(range(len(episodes)))
    rng.shuffle(order)
    donors = dict(zip(order, order[1:] + order[:1], strict=True))
    for i, episode in enumerate(episodes):
        data = episode.critic_inputs
        donor = episodes[donors[i]].critic_inputs
        indices = range(rng.randrange(min(stride, len(data))), len(data), stride)
        for j in indices:
            decision = episode.trajectory[j]
            xs.append(decision.features)
            extras.append(data[j])
            fake.append((*donor[min(j, len(donor) - 1)][:2], data[j][2]))
            outcomes.append(episode.row["reward"])
            predicted.append(decision.value)
            owners.append(i)
    return tuple(map(torch.tensor, (xs, extras, fake, outcomes, predicted, owners)))


def run(output, updates, epochs):
    started = monotonic()
    output.mkdir(parents=True, exist_ok=False)
    snapshot, archive, weights = initial_league()
    rng = Random(PROBE_SEED)
    bouts = []
    pool = Rollouts(8)
    try:
        for update in range(updates):
            batch, _ = pool.collect(snapshot, rng, jobs_for(PROBE_SEED, update, weights), None, lambda: None,
                                    cohorts=8, archived=archive, with_critic=True)
            bouts.extend(batch)
    finally:
        pool.close()
    Random(PROBE_SEED + 1).shuffle(bouts)
    split = int(.75 * len(bouts))
    train, test = bouts[:split], bouts[split:]
    assert {b.row["seed"] for b in train}.isdisjoint(b.row["seed"] for b in test)
    x, extra, fake, y, _, _ = panel(train, stride=4, seed=3)
    tx, te, tf, ty, base, owners = panel(test, stride=1, seed=7)
    variance = ty.var(unbiased=False).item()
    draws = torch.randint(len(test), (2000, len(test)), generator=torch.Generator().manual_seed(9))
    counts = torch.bincount(owners, minlength=len(test)).double()
    errors = {"existing": (base - ty).square()}
    for name, cols in VARIANTS.items():
        model = fit(x, (fake if name == "shuffled_health" else extra)[:, cols], y, epochs)
        with torch.no_grad():
            errors[name] = (model(tx, (tf if name == "shuffled_health" else te)[:, cols]) - ty).square()
        if name == "both":
            torch.save(model.state_dict(), output / "pretrained.pt")
    torch.save({"visible": tx[::4], "extra": te[::4], "target": ty[::4]}, output / "diagnostic_bank.pt")
    summary = {}
    for name, error in errors.items():
        delta = torch.bincount(owners, weights=(errors["visible"] - error).double(), minlength=len(test))
        gain = delta[draws].sum(1) / counts[draws].sum(1) / variance
        interval = torch.quantile(gain, torch.tensor([.025, .975], dtype=torch.float64)).tolist()
        summary[name] = dict(r2=1 - error.mean().item() / variance, ci_gain=interval,
                             late_r2=1 - error[te[:, 2] <= .5].mean().item() / variance)
    data = dict(fights=len(bouts), heldout=len(test), epochs=epochs, seed=PROBE_SEED,
                outside=(base.abs() > 1).float().mean().item(), results=summary, seconds=monotonic()-started)
    (output / "results.json").write_text(json.dumps(data, indent=2) + "\n")
    print(json.dumps(data), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--updates", type=int, default=48)
    parser.add_argument("--epochs", type=int, default=12)
    args = parser.parse_args()
    if args.updates < 4 or args.epochs < 1:
        parser.error("Use at least four collection batches and a positive fitting epoch count.")
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    run(args.output, args.updates, args.epochs)


if __name__ == "__main__":
    main()
