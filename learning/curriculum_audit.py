"""Evaluation-only ablations using completed curriculum checkpoints."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from time import perf_counter

import torch

from learning.curriculum import Collector, jobs_for, summary
from learning.curriculum_env import FEATURES, HEAD_NAMES, HEADS, bearing, controls
from learning.pilot import Policy
from physics.fixed_rule import has_pick


AIM = (0, 1)
TRAVEL = (2, 3, 4, 5)
ALL = range(len(HEADS))
MODES = (
    ("greedy", (), 1., False),
    ("sampled", ALL, 1., False),
    ("greedy-aim", (*TRAVEL, 6), 1., False),
    ("greedy-yaw", (1, *TRAVEL, 6), 1., False),
    ("greedy-pitch", (0, *TRAVEL, 6), 1., False),
    ("greedy-travel", (*AIM, 6), 1., False),
    ("sampled-tap-only", (6,), 1., False),
    ("sampled-aim-only", AIM, 1., False),
    ("greedy-zero-hidden", (), 1., True),
    ("temp-0.65", ALL, .65, False),
    ("temp-0.45", ALL, .45, False),
)


class AuditCollector(Collector):
    def __init__(self, policy, profile, sample, temperature, zero_hidden, seed):
        def forward(features, hidden):
            return policy(features, torch.zeros_like(hidden) if zero_hidden else hidden)
        super().__init__(forward, 12, torch.Generator().manual_seed(seed), profile, lambda: None)
        self.sample = sample
        self.temperature = temperature
        self.totals = Counter()
        self.entropy = torch.zeros(len(HEADS), dtype=torch.float64)
        self.mode_mass = torch.zeros_like(self.entropy)

    def choose(self, heads, observations, hidden, updated):
        logs = [head.log_softmax(-1) for head in heads]
        self.entropy += torch.stack([-(log.exp() * log).sum() for log in logs])
        self.mode_mass += torch.stack([log.max(-1).values.exp().sum() for log in logs])
        self.totals["joint_modal_mass"] += float(sum(log.max(-1).values for log in logs).exp().sum())
        self.totals["hidden_norm"] += float(hidden.norm(dim=-1).sum())
        self.totals["hidden_change"] += float((updated - hidden).norm(dim=-1).sum())
        modal = torch.stack([head.argmax(-1) for head in heads], dim=1)
        chosen = modal.clone()
        for i in self.sample:
            probs = (heads[i] / self.temperature).softmax(-1)
            chosen[:, i] = torch.multinomial(probs, 1, generator=self.generator).flatten()
        self.totals["joint_modal_executed"] += int(chosen.eq(modal).all(-1).sum())
        choices = chosen.tolist()
        for view, pick, greedy in zip(observations, choices, modal.tolist()):
            _, _, _, distance, yaw, pitch = bearing(view)
            action = controls(view, pick)
            self.totals.update(decisions=1, distance=distance, absolute_yaw_error=abs(yaw),
                               absolute_pitch_error=abs(pitch), in_center_range=int(distance < 3.4),
                               jumps_without_recent_hurt=int(action.movement.jump and view.own.hurt_time < 8))
            if action.attack_presses:
                good = has_pick(view, action.yaw, action.pitch)
                aligned = controls(view, greedy)
                self.totals.update(taps=1, tap_pick=int(good),
                                   tap_modal_aim_pick=int(has_pick(view, aligned.yaw, aligned.pitch)))
        return choices, [0.] * len(choices)

    def report(self):
        t = self.totals
        return dict(
            mean_entropy={name: value / t["decisions"] for name, value in zip(HEAD_NAMES, self.entropy.tolist())},
            modal_probability={name: value / t["decisions"] for name, value in zip(HEAD_NAMES, self.mode_mass.tolist())},
            decision_metrics={key: value / t["decisions"] for key, value in t.items()
                              if key not in ("decisions", "taps", "tap_pick", "tap_modal_aim_pick")},
            tap_pick=t["tap_pick"] / t["taps"] if t["taps"] else None,
            tap_modal_aim_pick=t["tap_modal_aim_pick"] / t["taps"] if t["taps"] else None,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--pairs", type=int, default=16)
    parser.add_argument("--locomotion", action="store_true", help="isolate individual movement heads")
    args = parser.parse_args()
    if not 1 <= args.pairs <= 32:
        parser.error("choose 1–32 fresh mirrored pairs")
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    policy = Policy(FEATURES, HEADS, scripted_prior=False)
    checkpoints = ("selected",) if args.locomotion else ("best-passive", "best-limited", "last-update", "selected")
    locomotion_modes = tuple((f"sampled-{HEAD_NAMES[head]}-only", (head,), 1., False) for head in TRAVEL) + (
        ("sampled-locomotion-only", TRAVEL, 1., False),
        ("sampled-zero-hidden", ALL, 1., True),
    )
    for checkpoint in checkpoints:
        state = torch.load(args.root / f"{checkpoint}.pt", weights_only=True)
        policy.load_state_dict(state["policy"])
        for rival, seed in (("Retaliation", 98_620_000), ("Counterstep", 98_621_000)):
            jobs = jobs_for(rival, seed, args.pairs)
            modes = locomotion_modes if args.locomotion else MODES if checkpoint == "selected" else MODES[:2]
            for mode, sample, temp, reset in modes:
                start = perf_counter()
                collector = AuditCollector(policy, defaultdict(float), sample, temp, reset, seed + 174)
                matches = collector.collect(jobs)
                print(json.dumps(dict(checkpoint=checkpoint, ticks=state["ticks"], mode=mode, rival=rival,
                                      seed=seed, seconds=perf_counter() - start, **summary(matches),
                                      **collector.report())), flush=True)


if __name__ == "__main__":
    main()
