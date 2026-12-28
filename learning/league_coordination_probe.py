"""Read-only probes of within-tick coordination and across-tick sampling consistency."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
import json
from multiprocessing import get_context
from pathlib import Path
from random import Random

import torch

from learning.bedwars_rollout import COHORT_SIZE, SeededCollector, load_snapshot, policy_snapshot
from learning.bedwars_space import ACTION_NAMES, OBSERVATION_SIZE
from learning.curriculum_env import bearing
from learning.league_actor_lr import COOL, tempered
from learning.league_coordination import actors, direct_bank, references

MOVEMENT = (2, 3, 4, 5, 7)
FROZEN_RIVALS = ("B-73907", "FrozenApproach")
MODES = ("sampled", "cool", "greedy", "coupled", "persistent", "older-zero")


def quantile(probs, draws, *, modal_first=False):
    """Inverse categorical CDF. Reordering bins leaves their marginal mass intact."""
    width = probs.shape[-1]
    order = torch.arange(width).expand_as(probs)
    if modal_first:
        modal = probs.argmax(-1, keepdim=True)
        order = (order - width * (order == modal)).argsort(-1)
        probs = probs.gather(-1, order)
    positions = torch.searchsorted(probs.double().cumsum(-1).contiguous(), draws[:, None].contiguous())
    return order.gather(-1, positions.clamp_max(width - 1)).flatten().tolist()


class ProbeCollector(SeededCollector):
    def __init__(self, model, rival, mode):
        super().__init__(model, None, lambda: None, False, sampled=mode != "greedy", current_rival=rival)
        self.mode = mode

    def make_match(self, job):
        match = super().make_match(job)
        match.coordination = Counter()
        match.probe_rng = Random(job.seed ^ 0xFCDB728541)
        match.quantiles = []
        match.previous_choices = None
        match.older_choices = None
        return match

    def encode(self, match, observation):
        visible = super().encode(match, observation)
        if self.mode == "older-zero":
            return (*visible[:OBSERVATION_SIZE], *(0.,) * 7, visible[-1])
        return visible

    def decide(self, heads, observations, hidden, updated, active):
        picks, log_probs, masks = super().decide(heads, observations, hidden, updated, active)
        probs = [head.softmax(-1) for head in heads]
        modes = [p.argmax(-1).tolist() for p in probs]
        if self.mode == "coupled":
            # Share a modal-first quantile across non-aim heads on half of decisions.
            # The independent mixture branch retains support for every action tuple.
            quantiles = [match.probe_rng.random() if match.probe_rng.random() < .5 else -1. for match, _ in active]
            draws = torch.tensor([max(0., u) for u in quantiles], dtype=torch.float64)
            for h in range(2, len(heads)):
                for i, choice in enumerate(quantile(probs[h], draws, modal_first=True)):
                    if quantiles[i] >= 0:
                        picks[i][h] = choice
        elif self.mode == "persistent":
            # Reuse the independent uniform draws for three observations. The policy
            # recomputes all logits and can change any input each decision.
            for match, _ in active:
                if match.coordination["decisions"] % 3 == 0:
                    match.quantiles = [match.probe_rng.random() for _ in MOVEMENT]
            for j, h in enumerate(MOVEMENT):
                draws = torch.tensor([match.quantiles[j] for match, _ in active], dtype=torch.float64)
                for chosen, choice in zip(picks, quantile(probs[h], draws), strict=True):
                    chosen[h] = choice
        entropy = torch.stack([-(p * h.log_softmax(-1)).sum(-1) for p, h in zip(probs, heads)], dim=1).tolist()
        modal_mass = torch.stack([p.amax(-1) for p in probs]).prod(0).tolist()
        move_mass = torch.stack([probs[h].amax(-1) for h in MOVEMENT]).prod(0).tolist()
        for i, ((match, _), obs) in enumerate(zip(active, observations, strict=True)):
            c = match.coordination
            a = tuple(picks[i])
            modal = tuple(column[i] for column in modes)
            grounded = obs.own.movement.on_ground
            near = bearing(obs)[3] <= 3.4
            _, _, w, strafe, jump, sprint, tap, sneak, use = a
            held = use in (1, 2)
            c.update(decisions=1, near=near, grounded=grounded, joint_modal=int(a == modal),
                     joint_modal_mass=modal_mass[i], movement_modal=int(all(a[h] == modal[h] for h in MOVEMENT)),
                     movement_modal_mass=move_mass[i], fwd=w == 1, back=w == 2, sprint=sprint, jump=jump,
                     sneak=sneak, held=held, press=use >= 2, tap=tap, tap_use=tap and held,
                     jump_ground=jump and grounded, forward_sprint_jump=w == 1 and sprint and jump,
                     sprint_without_forward=sprint and w != 1, sprint_sneak=sprint and sneak,
                     forward_strafe=w == 1 and strafe != 0, near_tap=near and tap,
                     tap_while_blocking=tap and obs.own.blocking)
            c[f"combo:{w},{strafe},{jump},{sprint},{sneak},{tap},{int(held)}"] += 1
            for h, name in enumerate(ACTION_NAMES):
                c[f"entropy_{name}"] += entropy[i][h]
                c[f"modal_{name}"] += int(a[h] == modal[h])
                if match.previous_choices is not None:
                    c[f"switch_{name}"] += int(a[h] != match.previous_choices[h])
                if match.older_choices is not None:
                    c[f"flicker_{name}"] += int(a[h] == match.older_choices[h] != match.previous_choices[h])
            if match.previous_choices is not None:
                c.update(transitions=1, tap_after_release=int(tap and match.previous_choices[8] in (1, 2) and not held),
                         entire_movement_switch=int(any(a[h] != match.previous_choices[h] for h in MOVEMENT)))
            if match.older_choices is not None:
                c["triples"] += 1
            match.older_choices, match.previous_choices = match.previous_choices, a
        return picks, log_probs, masks


def worker_init():
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)


def score(task):
    snapshot, rival, mode, jobs = task
    collector = ProbeCollector(load_snapshot(snapshot), load_snapshot(rival), mode)
    return [dict(match.result(), controls=dict(match.coordination)) for match in collector.collect(jobs)]


def probe_bank():
    for i, job in enumerate(direct_bank()):
        pair = i // 2
        if pair % 4 == (pair // 4) % 4:
            yield replace(job, seed=job.seed + 10_000, stratum="coordination-probe")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    torch.set_num_threads(1)
    rivals = references()
    jobs = tuple(probe_bank())
    cohorts = [jobs[i:i + COHORT_SIZE] for i in range(0, len(jobs), COHORT_SIZE)]
    with (args.output.open("x") as stream,
          ProcessPoolExecutor(max_workers=8, mp_context=get_context("spawn"), initializer=worker_init) as pool):
        for label, model, temperatures, digest in actors():
            for name in FROZEN_RIVALS:
                for mode in MODES:
                    actor = policy_snapshot(model, tempered(temperatures, COOL) if mode == "cool" else temperatures)
                    tasks = ((actor, rivals[name], mode, cohort) for cohort in cohorts)
                    wins = 0
                    for rows in pool.map(score, tasks):
                        for row in rows:
                            wins += int(row["win"])
                            stream.write(json.dumps(dict(row, policy=label, rival=name, mode=mode, sha256=digest)) + "\n")
                    stream.flush()
                    print(label, name, mode, wins, len(jobs), flush=True)


if __name__ == "__main__":
    main()
