"""Probe which sampled controls matter in frozen action-study candidates."""

import argparse
import json
from pathlib import Path

import torch

from learning.action_study import FeedForward, HEADS, JOINT, StudyCollector
from learning.curriculum import jobs_for, summary


class HybridCollector(StudyCollector):
    def __init__(self, policy, generator, joint, greedy_groups):
        super().__init__(policy, generator, lambda: None, joint, sampled=True)
        self.greedy_groups = greedy_groups

    def decide(self, heads, observations, hidden, updated, active):
        choices, probabilities, masks = super().decide(heads, observations, hidden, updated, active)
        travel = (2,) if self.joint else (2, 3)
        jump = (3,) if self.joint else (4,)
        indices = (travel if "travel" in self.greedy_groups else ()) + (jump if "jump" in self.greedy_groups else ())
        for index in indices:
            for decision, modal in zip(choices, heads[index].argmax(-1).tolist()):
                decision[index] = modal
        return choices, probabilities, masks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    for seed in (174, 519):
        for movement in ("independent", "joint"):
            joint = movement == "joint"
            model = FeedForward(JOINT if joint else HEADS)
            folder = args.root / f"mlp-{movement}-{seed}"
            model.load_state_dict(torch.load(folder / "selected.pt", weights_only=True)["policy"])
            for index, style in enumerate(("Retaliation", "Counterstep")):
                start = 114_850_000 + index * 1000
                for groups in ((), ("jump",), ("travel",), ("jump", "travel")):
                    collector = HybridCollector(model, torch.Generator().manual_seed(start + seed), joint, groups)
                    result = summary(collector.collect(jobs_for(style, start, 8)))
                    print(json.dumps(dict(movement=movement, seed=seed, style=style, modal=list(groups),
                                          **result)), flush=True)


if __name__ == "__main__":
    main()
