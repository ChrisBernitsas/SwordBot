"""Preserved observation-only headroom specialist wrapping an independent frozen policy."""

from random import Random

import torch

from learning.bedwars_rollout import Historical, SIZES
from learning.curriculum_env import bearing


class FourRuleOpponent:
    """Apply the four measured overlays in their original priority order."""

    def __init__(self, model, seed, *, sampled=True):
        if model.heads != SIZES or getattr(model, "recurrent", False) or getattr(model, "conditional", False):
            raise ValueError("use the original independent B-73907 checkpoint")
        self.base = Historical(model, seed)
        self.random = Random(seed)
        self.sampled = sampled

    @classmethod
    def from_frozen(cls, seed, *, sampled=True):
        from learning.bedwars_evolving_league import checkpoint_catalog
        from learning.bedwars_league_equipment import verified_snapshot
        from learning.bedwars_rollout import load_snapshot

        model = load_snapshot(verified_snapshot(*checkpoint_catalog()["B-73907"][:4]))
        return cls(model, seed, sampled=sampled)

    @torch.no_grad()
    def act(self, observation):
        features = self.base.encode(observation)
        logits = self.base.model(torch.tensor(features), None)[0]
        heads = logits.split(SIZES)
        if self.sampled:
            choices = [min(head.shape[-1] - 1, int((head.double().softmax(-1).cumsum(-1) <
                                                     self.random.random()).sum())) for head in heads]
        else:
            choices = [head.argmax().item() for head in heads]
        gap = bearing(observation)[3]
        if gap <= 6:
            if observation.own.hurt_time >= 8:
                choices[4] = 0
            elif observation.opponent.hurt_time >= 5:
                choices[8] = 1 if observation.own.blocking else 2
            elif gap <= 3.2:
                choices[6] = 1
            else:
                choices[3] = 0
        return self.base.apply(observation, tuple(choices))
