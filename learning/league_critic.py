"""Training-only bounded value model for terminal-reward flat-ground duels."""

import torch
from torch import nn

from learning.pilot_env import MAX_TICKS


def critic_features(match):
    server = match.scheduler.duel.server
    own = server[match.player].damage.health
    opponent = server[1 - match.player].damage.health
    return (opponent / 20, (own - opponent) / 20, (MAX_TICKS - match.ticks) / MAX_TICKS)


class PrivilegedCritic(nn.Module):
    def __init__(self, features, extras=3):
        super().__init__()
        size = features + extras
        self.register_buffer("center", torch.zeros(size))
        self.register_buffer("scale", torch.ones(size))
        self.network = nn.Sequential(nn.Linear(size, 72), nn.Tanh(), nn.Linear(72, 64),
                                     nn.Tanh(), nn.Linear(64, 1), nn.Tanh())

    def forward(self, visible, extra):
        features = torch.cat((visible, extra), dim=-1)
        return self.network((features - self.center) / self.scale).squeeze(-1)
