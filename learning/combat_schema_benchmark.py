"""Bounded schema throughput and real checkpoint migration check. Saves no weights."""

import argparse
from dataclasses import replace
import json
from pathlib import Path
from random import Random
from time import perf_counter
from types import SimpleNamespace

import torch

from diagnostics.human_reentry import rounds
from learning.bedwars_evolving_league import checkpoint_catalog
from learning.bedwars_league_equipment import verified_snapshot
from learning.bedwars_rollout import Historical, load_snapshot
from learning.combat_migration import (CompatibilityOpponent, ExpandedActor, legacy_history_choice,
                                       legacy_indices, to_v2)
from learning.combat_space import CombatInput, CombatSpec, relative_features
from learning.league_sequence_ppo import selected_log_probs
from learning.pilot import balanced_batches, lambda_returns
from learning.pilot_env import scenario
from physics.duel import TargetingYaw
from physics.fixed_rule import FixedRuleOpponent
from physics.native_combat_observation import SpatialBatch
from physics.native_event_wave import build


def references(*names):
    catalog = checkpoint_catalog()
    return {name: verified_snapshot(*catalog[name][:4]) for name in names}


def migration_check():
    results = {}
    samples = [scenario(306_111_000 + i, False, 80, TargetingYaw.BODY, yaw_offset=160,
                        client_feedback=True)[0] for i in range(5)]
    for label, data in references("FrozenV3", "FrozenV4", "B-73907").items():
        model = load_snapshot(data)
        count = 0
        for sampled in (False, True):
            for seat, s in enumerate(samples):
                old, new = Historical(model, 91 + seat, sampled=sampled), CompatibilityOpponent(model, 91 + seat,
                                                                                                sampled=sampled)
                # The static sampled poses exercise frozen decision and RNG parity. The rollout
                # benchmark below checks changing state and complete B-73907 outcomes.
                for _ in range(32):
                    obs, signals = s.observe(0), s.feedback(0)
                    expected = old.act(obs)
                    actual = new.act(obs, signals)
                    if expected.right_click is None:
                        if actual.right_click.presses or actual.right_click.held:
                            raise ValueError("legacy idle use changed")
                        actual = replace(actual, right_click=None)
                    if actual != expected:
                        raise ValueError(f"frozen migration diverged for {label}")
                    count += 1
        results[label] = count
    return results


def spatial_benchmark(library):
    rng = Random(711)
    results = {}
    bench = SpatialBatch(library, 4096)
    rows = [tuple(rng.uniform(-30, 30) for _ in range(9)) +
            tuple(rng.uniform(-720, 720) for _ in range(3)) for _ in range(4095)]
    rows.append((0.,) * 12)
    expected = [relative_features(row) for row in rows]
    for i, row in enumerate(rows):
        bench.inputs[i][:] = row
    actual = bench.run(len(rows))
    # Allow libm differences in float64; require exactly the same actor float32 inputs.
    max_error = max(abs(a - b) for row, want in zip(actual, expected, strict=True)
                    for a, b in zip(row, want, strict=True))
    if not torch.equal(torch.tensor([list(row) for row in actual]), torch.tensor(expected)):
        raise ValueError("native actor float32 spatial prefix diverged")
    for width in (1, 8, 64, 512, 4096):
        loops = max(32, 100_000 // width)
        begin = perf_counter()
        for _ in range(loops):
            bench.run(width)
        native = perf_counter() - begin
        begin = perf_counter()
        for _ in range(loops):
            for row in rows[:width]:
                relative_features(row)
        python = perf_counter() - begin
        begin = perf_counter()
        for _ in range(loops):
            for i in range(width):
                bench.inputs[i][:] = rows[i]
            output = bench.run(width)
            _ = [tuple(output[i]) for i in range(width)]
        adapter = perf_counter() - begin
        results[width] = {label: width * loops / elapsed
                          for label, elapsed in (("python", python), ("resident", native), ("adapter", adapter))}
    return dict(max_double_error=max_error, rows=len(rows), rows_per_second=results)


def recorded_spatial(library, folder):
    native = SpatialBatch(library, 4096)
    buffer = []
    samples = 0
    for client in ("lunar", "oneclient"):
        for start, rows, _ in rounds(folder / f"{client}.jsonl"):
            own_id = start["round"]["human_entity" if client == "lunar" else "bot_entity"]
            prior = None
            for tick in rows:
                if tick["type"] != "tick":
                    continue
                own = tick["me"]
                other = next((p for p in tick["others"] if p["id"] != own_id), None)
                if other is None:
                    prior = None
                    continue
                delta = tuple(b - a for a, b in zip(own["pos"], other["pos"], strict=True))
                move = (0., 0., 0.) if prior is None else tuple(b-a for a, b in zip(prior, other["pos"], strict=True))
                prior = other["pos"]
                buffer.append((*delta, *tick["motion"], *move, own["yaw"], other["yaw"], other["headYaw"]))
                if len(buffer) == native.capacity:
                    samples += check_spatial(native, buffer)
                    buffer.clear()
    return samples + check_spatial(native, buffer)


def check_spatial(native, rows):
    for i, row in enumerate(rows):
        native.inputs[i][:] = row
    output = native.run(len(rows))
    if not torch.equal(torch.tensor([list(output[i]) for i in range(len(rows))]),
                       torch.tensor([relative_features(row) for row in rows])):
        raise ValueError("recorded v2 spatial prefix diverged at actor precision")
    return len(rows)


def trial(snapshot, history, fights, *, feedback=True):
    old_model = load_snapshot(snapshot)
    spec = CombatSpec(max_attack_presses=1, history=history or 0)
    spec.check_training()
    torch.manual_seed(981)
    if history is not None:
        actor = ExpandedActor(spec, old_model)
    else:
        actor = old_model.requires_grad_(True)
    index = [torch.tensor(row) for row in legacy_indices(old_model.heads)]

    def batch_logits(legacy, modern=(), masks=()):
        if history is None:
            return actor(legacy, None)[0].split(actor.heads, -1)
        return actor(modern, masks, legacy=legacy)[0]

    frozen_episodes, digests, rolls = [], [], []
    ticks = 0
    begin = perf_counter()
    for g in range(fights):
        seat = g % 2
        s, seeds, _ = scenario(365_910_000 + g // 2, bool(seat), 95, TargetingYaw.BODY,
                               max_ticks=250, client_feedback=feedback)
        rival = FixedRuleOpponent(seeds[1])
        legacy = Historical(old_model, seeds[0])
        new = CombatInput(spec) if history is not None else None
        steps, choices_log = [], []

        @torch.no_grad()
        def act(player, _, obs):
            if player != seat:
                return rival.act(obs)
            features = legacy.encode(obs)
            old = torch.tensor(features)
            if new is None:
                picks = batch_logits(old)
                action = tuple(torch.multinomial(head.softmax(-1), 1, generator=legacy.random).item() for head in picks)
                stored = action
                result = legacy.apply(obs, action)
                row, mask = (), ()
            else:
                encoded = new.observe(obs, s.feedback(seat))
                row, mask = encoded.values, encoded.attack_mask
                picks = batch_logits(old, torch.tensor(row), torch.tensor(mask))
                action = tuple(torch.multinomial(head[ids].softmax(-1), 1, generator=legacy.random).item()
                               for head, ids in zip(picks, index, strict=True))
                stored = to_v2(old_model.heads, action)
                result = new.apply(stored)
                legacy.features.record(legacy_history_choice(old_model.heads, stored))
            log_prob = selected_log_probs(picks, torch.tensor(stored)).sum().item()
            steps.append((features, row, mask, stored, log_prob))
            choices_log.append(action)
            return result

        while s.duel.outcome is None:
            step = s.step_observed(act)
        ticks += step.server.tick
        reward = 1. if step.server.outcome.winner == seat else -1.
        targets = [SimpleNamespace(value=0., reward=reward if i == len(steps) - 1 else 0.) for i in range(len(steps))]
        rolls.extend(steps)
        frozen_episodes.extend(lambda_returns(targets, 1., .95))
        digests.append((step.server.tick, step.server.outcome, tuple(choices_log), s.duel.server))
    collect = perf_counter() - begin
    start_opt = perf_counter()
    old, new, masks, actions, old_logp = zip(*rolls, strict=True)
    old, new, masks, actions, old_logp = (torch.tensor(x) for x in (old, new, masks, actions, old_logp))
    advantages = torch.tensor(frozen_episodes)
    advantages = (advantages - advantages.mean()) / max(1e-8, advantages.std(unbiased=False))
    with torch.no_grad():
        actual = selected_log_probs(batch_logits(old, new, masks), actions).sum(-1)
        parity = (actual - old_logp).abs().max().item()
    if parity > 2e-5:
        raise ValueError(f"rollout-to-update log-probability diverged by {parity}")
    optimizer = torch.optim.Adam((p for p in actor.parameters() if p.requires_grad), lr=1e-4)
    largest_grad = 0.
    for ids in balanced_batches(torch.arange(len(actions)), 4):
        logits = batch_logits(old[ids], new[ids], masks[ids])
        ratio = (selected_log_probs(logits, actions[ids]).sum(-1) - old_logp[ids]).exp()
        adv = advantages[ids]
        loss = -torch.minimum(ratio * adv, ratio.clamp(.8, 1.2) * adv).mean()
        optimizer.zero_grad()
        loss.backward()
        grad = torch.nn.utils.clip_grad_norm_(actor.parameters(), .5, error_if_nonfinite=True)
        largest_grad = max(largest_grad, grad.item())
        optimizer.step()
    opt = perf_counter() - start_opt
    return dict(fights=fights, ticks=ticks, decisions=len(rolls), features=len(rolls[0][0]) if history is None else spec.features,
                collect_seconds=collect, optimize_seconds=opt, ticks_per_second=ticks / (collect + opt),
                max_rollout_learner_logprob_error=parity, max_unclipped_grad=largest_grad), digests


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fights", type=int, default=12)
    parser.add_argument("--library", type=Path, required=True)
    parser.add_argument("--capture", type=Path)
    args = parser.parse_args()
    torch.set_num_threads(1)
    print(json.dumps(dict(migrated_decisions=migration_check())), flush=True)
    library = build(args.library.resolve())
    print(json.dumps(dict(native=spatial_benchmark(library))), flush=True)
    if args.capture:
        print(json.dumps(dict(recorded_spatial_rows=recorded_spatial(library, args.capture))), flush=True)
    snapshot = references("B-73907")["B-73907"]
    # Prime the optimizer machinery once before timing the real bounded updates.
    dummy = torch.nn.Parameter(torch.zeros(1))
    warm = torch.optim.Adam([dummy])
    dummy.square().sum().backward()
    warm.step()
    uninstrumented, original = trial(snapshot, None, args.fights, feedback=False)
    print(json.dumps(dict(history=None, feedback=False, **uninstrumented)), flush=True)
    baseline = None
    for history in (None, 0, 10, 20, 40):
        result, outcomes = trial(snapshot, history, args.fights)
        if baseline is None:
            baseline = outcomes
            result["duels_different_from_no_feedback"] = sum(a != b for a, b in zip(baseline, original, strict=True))
            result["winners_different_from_no_feedback"] = sum(a[1] != b[1] for a, b in zip(baseline, original, strict=True))
        elif outcomes != baseline:
            raise ValueError("full migrated outcomes or selected actions changed")
        print(json.dumps(dict(history=history, feedback=True, **result)), flush=True)


if __name__ == "__main__":
    main()
