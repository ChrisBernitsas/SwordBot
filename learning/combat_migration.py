"""Exact frozen execution and optional trainable expansion to flat-bedwars-v2."""

from functools import lru_cache
from math import log

import torch
from torch import nn

from learning.bedwars_rollout import Historical, SIZES
from learning.combat_space import CombatInput, CombatSpec, PITCH_COUNTS, YAW_COUNTS
from learning.curriculum_env import HEADS, PITCH, YAW

COMPATIBILITY = CombatSpec(max_attack_presses=1, clicks_per_second=None, history=0)


@lru_cache(maxsize=2)
def legacy_indices(heads):
    if heads not in (HEADS, SIZES):
        raise ValueError("unsupported frozen action schema")
    return (tuple(YAW_COUNTS.index(x) for x in YAW), tuple(PITCH_COUNTS.index(x) for x in PITCH),
            *(tuple(range(n)) for n in heads[2:]), *(((0,), (0,)) if heads == HEADS else ()))


def to_v2(heads, choices):
    if len(choices) != len(heads):
        raise ValueError("choice width does not match frozen heads")
    mapping = legacy_indices(heads)
    return (*(mapping[i][j] for i, j in enumerate(choices)), *((0, 0) if heads == HEADS else ()))


def legacy_history_choice(heads, choices):
    """Represent newly unlocked actions for the legacy prior's history lane."""
    yaw, pitch, fore, strafe, jump, sprint, attack, sneak, use = choices
    aim = (min(range(len(YAW)), key=lambda i: abs(YAW[i] - YAW_COUNTS[yaw])),
           min(range(len(PITCH)), key=lambda i: abs(PITCH[i] - PITCH_COUNTS[pitch])))
    base = (*aim, fore, strafe, jump, sprint, int(attack > 0))
    return base if heads == HEADS else (*base, sneak, use)


class CompatibilityOpponent:
    """Delegate frozen sampling and history, then translate the selected intent."""

    def __init__(self, model, seed, *, sampled=True):
        self.legacy = Historical(model, seed, sampled=sampled)
        self.input = CombatInput(COMPATIBILITY)

    @torch.no_grad()
    def act(self, observation, feedback):
        # Historical implements the frozen choice pipeline, including exact RNG calls.
        legacy = self.legacy
        values = legacy.encode(observation)
        self.input.observe(observation, feedback)
        if hasattr(legacy.model, "choose"):
            state, legacy.hidden = legacy.model.encode_sequence(torch.tensor([[values]]), legacy.hidden)
            choices = tuple(legacy.model.choose(state[:, 0], legacy.uniforms() if legacy.sampled else None)[0][0].tolist())
        else:
            logits, _, _ = legacy.model(torch.tensor(values), None)
            choices = legacy.choose_legacy(logits)
        legacy.apply(observation, choices)
        return self.input.apply(to_v2(legacy.model.heads, choices))


class ExpandedActor(nn.Module):
    """Independent heads with a fresh encoder or an optional frozen legacy prior.

    A prior receives its separately encoded exact legacy input. The new residual
    sees only v2 client features. Disabled bins have zero probability until opened.
    """

    def __init__(self, spec, frozen=None, *, allow_multi_tap=False):
        super().__init__()
        spec.check_training(allow_multi_tap=allow_multi_tap)
        self.spec = spec
        self.frozen = frozen
        if frozen is not None:
            if getattr(frozen, "recurrent", False) or getattr(frozen, "conditional", False):
                raise ValueError("trainable migration currently supports independent feed-forward priors")
            frozen.eval().requires_grad_(False)
            self.mapping = legacy_indices(frozen.heads)
            for h, indices in enumerate(self.mapping):
                self.register_buffer(f"indices_{h}", torch.tensor(indices, dtype=torch.long), persistent=False)
        self.encoder = nn.Sequential(nn.Linear(spec.features, 72), nn.Tanh(), nn.Linear(72, 64), nn.Tanh())
        self.output = nn.Linear(64, sum(spec.sizes))
        self.value = nn.Linear(64, 1)
        if frozen is not None:
            nn.init.zeros_(self.output.weight)
            nn.init.zeros_(self.output.bias)

    def forward(self, visible, attack_mask, *, legacy=None, unlock=False, new_action_mass=None):
        state = self.encoder(visible)
        heads = self.output(state).split(self.spec.sizes, -1)
        if self.frozen is not None:
            if legacy is None:
                raise ValueError("a legacy prior requires exact legacy inputs")
            with torch.no_grad():
                original = self.frozen(legacy, None)[0].split(self.frozen.heads, -1)
            priors = (*original, *(state.new_zeros((*state.shape[:-1], 1))
                                   for _ in range(len(heads) - len(original))))
            expanded = []
            for h, (residual, prior) in enumerate(zip(heads, priors, strict=True)):
                indices = getattr(self, f"indices_{h}")
                indices = indices.expand(*residual.shape[:-1], -1)
                if indices.max() >= residual.shape[-1]:
                    raise ValueError("expanded head omits a legacy action")
                if unlock:
                    n_new = residual.shape[-1] - prior.shape[-1]
                    if new_action_mass is not None and n_new:
                        floor = (prior.logsumexp(-1, keepdim=True)
                                 + log(new_action_mass / ((1 - new_action_mass) * n_new))).expand_as(residual)
                    else:
                        floor = (prior.min(-1, keepdim=True).values - 8.).expand_as(residual)
                else:
                    floor = torch.full_like(residual, -torch.inf)
                expanded.append(residual + floor.scatter(-1, indices, prior))
            heads = tuple(expanded)
        return (*heads[:6], heads[6].masked_fill(~attack_mask, -torch.inf), *heads[7:]), self.value(state).squeeze(-1)
