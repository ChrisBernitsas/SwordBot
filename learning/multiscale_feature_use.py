"""Measure action-distribution changes on identical, full-policy decision rows."""

import argparse
from functools import partial
from itertools import product
import json
from pathlib import Path

import torch

from learning import combat_stage0_review as review
from learning.multiscale_review import COURSES, SEEDS
from learning.terrain_edge_comparison import EdgePressureGame, cps_fight

GROUPS = ("local", "medium", "far", "opponent", "all-support")
HEADS = ("yaw", "pitch", "forward", "strafe", "jump", "sprint", "attack", "sneak", "use")


class FeatureGame(EdgePressureGame):
    def __init__(self, *args, label, **kwargs):
        super().__init__(*args, **kwargs)
        self.label = label
        self.inputs = []

    def submit(self, player, obs, client, values, choices, lp):
        if player == self.player:
            self.inputs.append(values)
        super().submit(player, obs, client, values, choices, lp)

    def result(self):
        result = super().result()
        inputs = torch.tensor(self.inputs)
        model = review.ACTORS[self.label]
        with torch.no_grad():
            reference = [head.softmax(-1) for head in model.given(inputs, None)]
            result.row["fixed_input_effect"] = {}
            for group in GROUPS:
                variant = review.ACTORS[f"{self.label}-no-{group}"]
                review.set_cap(variant, 12)
                reduced = [head.softmax(-1) for head in variant.given(inputs, None)]
                tv = torch.stack([.5 * (a - b).abs().sum(-1) for a, b in zip(reference, reduced, strict=True)], -1)
                changed = torch.stack([a.argmax(-1) != b.argmax(-1) for a, b in zip(reference, reduced, strict=True)], -1)
                result.row["fixed_input_effect"][group] = dict(
                    count=len(inputs), tv_sum=tv.sum(0).tolist(),
                    changed_any=int(changed.any(-1).sum()), changed_by_head=changed.sum(0).tolist())
        return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("run", type=Path)
    p.add_argument("ablation_dir", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    cfg = json.loads((args.run / "config.json").read_text())
    directory = args.ablation_dir.resolve()
    target = args.output.resolve()
    labels = ("A-611", "B-611", "A-3683")
    paths = {model: str(directory / f"{model}.pt")
             for label in labels for model in (label, *(f"{label}-no-{group}" for group in GROUPS))}
    review.initialize(paths, cfg["artifact_root"], cfg["combat_profiles"]["vanilla"])
    seed = SEEDS["ablate"] + 2000
    with target.open("x", buffering=1) as stream:
        for label, course in product(labels, COURSES):
            rows = cps_fight((label, "P4", course, (12, 12), 150, 4, seed),
                             game_type=partial(FeatureGame, label=label))
            for row in rows:
                print(json.dumps(row), file=stream)


if __name__ == "__main__":
    main()
