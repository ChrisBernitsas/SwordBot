"""Optional terrain residual over a V2 actor with an unchanged action schema."""

import torch
from torch import nn

from learning.bedwars_train import FEATURES
from learning.nextgen_rollout import Actor
from physics.terrain_observation import VOXEL_SCHEMA, voxel_width


def combat_width(spec):
    return FEATURES + spec.features + spec.sizes[6]


class TerrainActor(Actor):
    def __init__(self, base, radius=2):
        super().__init__("D", None, spec=base.spec, allow_multi_tap=True)
        self.policy.load_state_dict(base.policy.state_dict())
        self.terrain_radius = radius
        self.voxels = voxel_width(radius)
        self.residual = nn.Sequential(nn.Linear(self.voxels,32),nn.Tanh(),
                                      nn.Linear(32,sum(self.heads)))
        nn.init.zeros_(self.residual[-1].weight)
        nn.init.zeros_(self.residual[-1].bias)

    def terrain_manifest(self):
        return dict(schema=VOXEL_SCHEMA,radius=self.terrain_radius)

    def given(self, rows, choices):
        base, terrain = rows.split((combat_width(self.spec),self.voxels),dim=-1)
        heads = super().given(base,choices)
        delta = self.residual(terrain).split(self.heads,-1)
        return tuple(h+d for h,d in zip(heads,delta,strict=True))



def attach_terrain(learner, radius):
    """Add a zero-output residual while keeping every existing Adam parameter."""
    actor = TerrainActor(learner.actor,radius)
    actor.policy = learner.actor.policy
    learner.actor = actor
    learner.opt.add_param_group({"params":list(actor.residual.parameters())})


def terrain_manifest(state, actor):
    if isinstance(actor,TerrainActor):
        return dict(state,terrain=actor.terrain_manifest())
    return state
