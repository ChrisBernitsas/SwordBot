"""League actor with optional residual recurrence and conditional action logits."""

import torch
from torch import nn
from torch.nn import functional as F

from learning.action_study import FeedForward

# Ordering for the nine Bedwars heads. The public action tuple retains its schema.
ORDER = (0, 1, 2, 3, 5, 4, 7, 8, 6)
MEMORY = 32


class LeagueActor(FeedForward):
    def __init__(self, heads, *, temperatures, input_features, recurrent=False, conditional=False):
        super().__init__(heads, temperatures=temperatures, input_features=input_features)
        if len(heads) != len(ORDER):
            raise ValueError("LeagueActor requires the complete nine-head action schema")
        self.architecture = recurrent, conditional
        self.recurrent = recurrent
        self.conditional = conditional
        self.order = ORDER if conditional else tuple(range(len(heads)))
        if recurrent:
            self.memory = nn.GRU(64, MEMORY, batch_first=True)
            self.memory_out = nn.Linear(MEMORY, 64, bias=False)
            nn.init.zeros_(self.memory_out.weight)
        if conditional:
            adapters = [None] * len(heads)
            width = 0
            for i in self.order:
                if width:
                    adapters[i] = nn.Linear(width, heads[i], bias=False)
                    nn.init.zeros_(adapters[i].weight)
                width += heads[i]
            self.prefix_adapters = nn.ModuleList(adapters)

    def encode_sequence(self, visible, hidden=None):
        state = self.encoder(visible)
        if self.recurrent:
            history, hidden = self.memory(state, hidden)
            state = state + self.memory_out(history)
        return state, hidden

    def base_heads(self, state):
        logits = self.logits(state)
        if self.head_scales is not None:
            logits = logits * self.head_scales
        return logits.split(self.heads, -1)

    def conditional_head(self, h, base, prefix):
        if not self.conditional or not prefix:
            return base
        start = sum(self.heads[:h])
        residual = self.prefix_adapters[h](torch.cat(prefix, dim=-1))
        if self.head_scales is not None:
            residual = residual * self.head_scales[start:start + self.heads[h]]
        return base + residual

    def given(self, state, actions):
        """Teacher-force the recorded action prefix without altering its probabilities."""
        base = self.base_heads(state)
        if not self.conditional:
            return base
        outputs = [None] * len(self.heads)
        prefix = []
        for h in self.order:
            outputs[h] = self.conditional_head(h, base[h], prefix)
            prefix.append(F.one_hot(actions[..., h], self.heads[h]).to(state.dtype))
        return tuple(outputs)

    def choose(self, state, uniforms=None):
        """Return canonical choices and selected conditional log-probabilities."""
        base = self.base_heads(state)
        picks, terms, prefix = [None] * len(self.heads), [None] * len(self.heads), []
        for h in self.order:
            logits = self.conditional_head(h, base[h], prefix)
            lp = logits.log_softmax(-1)
            if uniforms is None:
                index = lp.argmax(-1, keepdim=True)
            else:
                cdf = lp.double().exp().cumsum(-1).contiguous()
                index = torch.searchsorted(cdf, uniforms[..., h:h+1].contiguous()).clamp_max(self.heads[h] - 1)
            picks[h] = index
            terms[h] = lp.gather(-1, index)
            if self.conditional:
                prefix.append(F.one_hot(index.squeeze(-1), self.heads[h]).to(state.dtype))
        return torch.cat(picks, -1), torch.cat(terms, -1)

    def forward(self, features, hidden):
        if self.conditional:
            raise ValueError("A conditional actor requires choose() or given()")
        state, hidden = self.encode_sequence(features, hidden)
        return torch.cat(self.base_heads(state), -1), self.value(state).squeeze(-1), hidden
