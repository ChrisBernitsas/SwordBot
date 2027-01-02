"""Matched v1/v2 clients over the reference scheduler, with isolated policy inputs."""

from collections import Counter
from dataclasses import dataclass
from math import hypot
from random import Random
from time import perf_counter

import torch
from torch import nn

from learning.bedwars_mixed import DISTANCE_BANDS
from learning.bedwars_rollout import Historical, MIXED_SCRIPTS, SIZES, load_snapshot
from learning.bedwars_space import History, decode
from learning.bedwars_train import FEATURES
from learning.combat_migration import ExpandedActor, legacy_history_choice
from learning.combat_space import ClickBudget, CombatInput, CombatSpec, PITCH_COUNTS, YAW_COUNTS
from learning.curriculum_env import Retaliator, bearing
from learning.engagement_benchmark import gap_projection, rival_for
from learning.four_rule_opponent import FourRuleOpponent
from learning.league_critic import PrivilegedCritic, critic_features
from learning.league_sequence_ppo import selected_log_probs
from learning.pilot import Decision
from learning.pilot_env import LoadoutOptions, scenario
from learning.reentry_specialist import PARAMETER_PRESETS, ReentrySpecialist
from learning.scripted_population import SparringOpponent
from physics.combat_rules import VANILLA
from physics.duel import AttackIntent, DuelAction, EndReason, TargetingYaw
from physics.equipment import Armor
from physics.fixed_rule import has_pick
from physics.practice_hacker import PracticeHacker
from physics.scheduler import SprintAction, Stage, VelocityUpdate

SPEC = CombatSpec(max_attack_presses=1, history=10)


class Actor(nn.Module):
    recurrent = conditional = False

    def __init__(self, arm, snapshot, *, spec=SPEC, allow_multi_tap=False):
        super().__init__()
        self.arm = arm
        self.spec = spec
        self.heads = SIZES if arm in ("A", "B") else spec.sizes
        if arm in ("A", "B"):
            self.policy = load_snapshot(snapshot)
            self.policy.requires_grad_(arm == "B")
        else:
            self.policy = ExpandedActor(spec, load_snapshot(snapshot) if arm == "C" else None,
                                        allow_multi_tap=allow_multi_tap)
            if arm == "D":
                # A small-motion initialization leaves all actions possible while
                # avoiding a nearly uniform distribution over ±180-degree turns.
                with torch.no_grad():
                    yaw, pitch, *_ = self.policy.output.bias.split(self.heads)
                    yaw.copy_(torch.tensor([-abs(x) / 140 for x in YAW_COUNTS]))
                    pitch.copy_(torch.tensor([-abs(x) / 70 for x in PITCH_COUNTS]))

    def encode_sequence(self, rows):
        return rows, None

    def given(self, rows, _choices):
        old = rows[..., :FEATURES]
        if self.arm in ("A", "B"):
            return self.policy(old, None)[0].split(self.heads, -1)
        mask_size = self.heads[6]
        heads, _ = self.policy(rows[..., FEATURES:-mask_size], rows[..., -mask_size:].bool(),
                               legacy=old, unlock=self.arm == "C", new_action_mass=.015)
        # The corrected independent PPO entropy multiplies p by log(p).
        # A finite sentinel preserves an exactly zero probability on masked bins.
        return tuple(x.masked_fill(torch.isneginf(x), -1e9) for x in heads)


class Critic(PrivilegedCritic):
    def forward(self, visible, extra):
        return super().forward(visible[..., :FEATURES], extra)


class DecisionClient:
    def __init__(self, actor, seed, world=None):
        self.actor = actor
        self.legacy = History()
        self.modern = CombatInput(actor.spec) if actor.arm in ("C", "D") else None
        self.rng = Random(seed)
        self.world = world

    def encode(self, observation, feedback):
        legacy = self.legacy.encode(observation)
        if self.modern is None:
            return legacy
        frame = self.modern.observe(observation, feedback)
        # D's actor never reads legacy features. The common critic still uses that lane.
        values = (*legacy, *frame.values, *frame.attack_mask)
        if hasattr(self.actor, "terrain_radius"):
            from physics.terrain_observation import multiscale_support, voxel_patch

            own = observation.own.movement.position
            local = voxel_patch(self.world, own, self.actor.terrain_radius)
            if self.actor.multiscale is not None:
                return (*values, *local, *multiscale_support(self.world, own, observation.opponent.feet))
            return (*values, *local)
        return values

    def action(self, observation, choices):
        if self.modern is None:
            self.legacy.record(choices)
            return decode(observation, choices)
        self.legacy.record(legacy_history_choice(SIZES, choices))
        return self.modern.apply(choices)


def opponent_for(name, seed, frozen, sampled):
    if name == "Passive":
        return lambda _: DuelAction()
    if name in ("Limited", "Retaliation", "Counterstep"):
        return Retaliator(name, seed).act
    if name == "FourRule":
        return FourRuleOpponent(frozen["B-73907"], seed, sampled=sampled).act
    if name == "HumanReentryLive":
        from learning.human_reentry import HumanReentryLive
        return HumanReentryLive(seed).act
    from learning.reentry_cycle import CYCLE_PRESETS, ReentryCycle
    if name in CYCLE_PRESETS:
        return ReentryCycle(seed, CYCLE_PRESETS[name]).act
    if name in PARAMETER_PRESETS:
        return ReentrySpecialist(seed, PARAMETER_PRESETS[name]).act
    if name == "P4":
        return PracticeHacker(seed).act
    if name in frozen:
        return Historical(frozen[name], seed, sampled=sampled).act
    if name in MIXED_SCRIPTS:
        return SparringOpponent(MIXED_SCRIPTS[name], seed).act
    rival = rival_for(name, seed)
    return getattr(rival, "act", rival)


@dataclass
class Bout:
    row: dict
    trajectory: list
    critic_inputs: list | torch.Tensor
    features: torch.Tensor | None = None


class Game:
    def __init__(self, job, learner, frozen, *, other=None, sampled=True, training=False, measure=True, swap_roles=False, terrain=None, terrain_spawns=None, administrative_limit=False, combat_rules=VANILLA, loadouts=None, reference_cps=None, approach_motion=((0., 0.), (0., 0.))):
        if job.stratum == "one-hit":
            half = (1.18, 1.45)
            settings = dict(loadouts=(LoadoutOptions(), LoadoutOptions((Armor(),), (2.4, 4.))),
                            role_rtt_ranges=job.rtt)
        elif job.stratum == "foundation":
            half = (1.25, 1.65)
            settings = dict(loadouts=(LoadoutOptions(), LoadoutOptions(health=(2.4, 4.))),
                            role_rtt_ranges=((0, 20), (0, 20)))
        else:
            half = tuple(x / 2 for x in DISTANCE_BANDS[job.band])
            settings = dict(loadouts=job.loadouts(), role_rtt_ranges=job.rtt)
        if loadouts is not None:
            settings["loadouts"] = loadouts
        self.scheduler, seeds, rtt = scenario(job.seed, bool(job.side) ^ swap_roles, 0, TargetingYaw.BODY,
            half_separation=half, yaw_offset=job.yaw, approach_motion=approach_motion, max_ticks=job.tick_limit or 300,
            client_feedback=True, terrain=terrain, terrain_spawns=terrain_spawns,
            administrative_limit=administrative_limit, combat_rules=combat_rules, **settings)
        self.rtt = rtt[::-1] if swap_roles else rtt
        self.armor = job.armor[::-1] if swap_roles else job.armor
        own_seed, other_seed = seeds[::-1] if swap_roles else seeds
        self.job, self.player, self.sampled, self.training, self.measure = job, job.side, sampled, training, measure
        self.players = {job.side: DecisionClient(learner, own_seed, self.scheduler.duel._world)}
        if other:
            self.players[1-job.side] = DecisionClient(other, other_seed, self.scheduler.duel._world)
        self.rival = None if other else opponent_for(job.rival, other_seed, frozen, sampled)
        self.historical = None if other or job.rival not in frozen else self.rival.__self__
        self.reference_budget = (ClickBudget(CombatSpec(clicks_per_second=reference_cps))
                                 if reference_cps is not None and other is None else None)
        self.trajectory, self.extras = [], []
        self.exchange = self.pending_action = None
        self.outcome = None
        self.stats = Counter()
        self.starting_health = tuple(self.scheduler.duel.server[i].damage.health for i in (job.side, 1-job.side))
        self.kit = tuple((self.scheduler.duel.server[i].damage.armor_points, self.scheduler.duel.server[i].weapon.name)
                         for i in (job.side, 1-job.side))
        self.pos = self.positions()
        self.contacted = False
        self.exiting = None
        self.ticks = 0
        self.last_velocity = -10**12
        self.last_attack = -10**12

    def positions(self):
        return tuple(self.scheduler.duel.server[i].feet for i in (self.player, 1-self.player))

    def advance(self, profile=None):
        while self.outcome is None:
            if self.exchange is None:
                self.exchange = self.scheduler.step_inputs()
                self.pending_action = None
            try:
                player, _ = self.exchange.send(self.pending_action)
            except StopIteration as end:
                frame = end.value
                self.ticks, self.outcome, self.exchange = frame.server.tick, frame.server.outcome, None
                if self.measure:
                    self.measure_frame(frame)
                continue
            obs = self.scheduler.observe(player)
            if player in self.players:
                client = self.players[player]
                return player, obs, client, client.encode(obs, self.scheduler.feedback(player))
            if profile is not None and self.historical is not None:
                begin = perf_counter()
                self.pending_action = self.rival(obs)
                profile["historical_inference_s"] += perf_counter() - begin
            else:
                self.pending_action = self.rival(obs)
            if self.reference_budget is not None:
                self.pending_action = self.reference_budget.limit_taps(
                    self.scheduler.feedback(player).time_ns, self.pending_action)
        if self.training and self.trajectory and self.outcome.reason is not EndReason.TRUNCATED:
            self.trajectory[-1].reward = 1. if self.outcome.winner == self.player else -1.
        return None

    def submit(self, player, obs, client, values, choices, lp):
        action = client.action(obs, choices)
        if player == self.player:
            if self.training:
                self.trajectory.append(Decision(values, None, choices, lp, 0.))
                self.extras.append(critic_features(self))
            if self.measure:
                self.measure_action(obs, action)
        self.pending_action = action

    def measure_action(self, obs, action):
        _, _, _, gap, yaw_error, _ = bearing(obs)
        keys = action.movement
        tap = action.attack_presses
        turn_error = (yaw_error - (action.yaw - obs.own.yaw) + 180) % 360 - 180
        self.stats[f"press_count_{tap}"] += 1
        self.stats.update(decisions=1, taps=tap, taps_far=tap if gap > 3.6 else 0,
                          valid_picks=tap if tap and has_pick(obs, action.yaw, action.pitch) else 0,
                          forward=keys.forward, lateral=keys.left or keys.right, back=keys.back, jumps=keys.jump,
                          left=keys.left, right=keys.right, sneak=keys.sneak, sprint_input=keys.sprint,
                          jump_hurt=keys.jump and obs.own.hurt_time >= 8, block=obs.own.blocking,
                          use=bool(action.right_click and action.right_click.held),
                          aligned=abs(turn_error) <= 15, far=gap >= 6.,
                          far_aligned=gap >= 6. and abs(turn_error) <= 15,
                          yaw_over_27=abs(action.yaw - obs.own.yaw) > 27.0001)

    def measure_frame(self, frame):
        current = self.positions()
        gap, inward, opponent_inward = gap_projection(self.pos, current)
        old_gap = hypot(self.pos[0][0]-self.pos[1][0], self.pos[0][2]-self.pos[1][2])
        self.pos = current
        self.stats.update(under2=gap < 2., fighting_range=2. <= gap <= 3.4,
                          mid_range=3.4 < gap < 6., range_sum=gap)
        if gap <= 3.4:
            if not self.contacted:
                self.stats["first_contact"] = self.ticks
                self.contacted = True
            if self.exiting is not None:
                self.stats.update(reentries=1, reentry_ticks=self.ticks-self.exiting)
                self.exiting = None
        if self.contacted and gap > 4. and self.exiting is None:
            self.exiting = self.ticks
            self.stats["exits"] += 1
        if old_gap >= 4. and opponent_inward < -.05:
            self.stats.update(flee_ticks=1, pursuing=inward > .05, closing_flee=old_gap-gap > .02)
        applied = []
        for event in frame.packets:
            if event.packet.player != self.player:
                continue
            p = event.packet.payload
            if event.stage is Stage.APPLIED and isinstance(p, VelocityUpdate):
                applied.append(event.time_ns)
            if event.stage is Stage.GENERATED and isinstance(p, AttackIntent):
                self.last_attack = event.time_ns
            if event.stage is Stage.GENERATED and isinstance(p, SprintAction):
                self.stats["sprint_starts" if p.active else "sprint_stops"] += 1
                if p.active and 0 <= event.time_ns-self.last_attack <= 200_000_000:
                    self.stats["sprint_after_attack"] += 1
        for client in frame.clients:
            if client.player != self.player:
                continue
            takeoff = client.state.movement.jump_ticks == 10
            delta = client.time_ns - max((t for t in applied if t <= client.time_ns), default=self.last_velocity)
            self.stats.update(takeoffs=takeoff, sprint_takeoffs=takeoff and client.state.movement.sprinting,
                              takeoff_near_velocity=takeoff and 0 <= delta <= 150_000_000)
        if applied:
            self.last_velocity = applied[-1]
        for hit in frame.server.attacks:
            own = hit.intent.attacker == self.player
            if own:
                self.stats.update(sent=1, accepted=hit.damage.accepted)
            if hit.damage.accepted:
                self.stats["damage_dealt" if own else "damage_taken"] += hit.damage.applied_damage
                if own:
                    self.stats.update(criticals=hit.damage.critical_eligible, sprint_hits=hit.damage.sprint_bonus,
                                      stronger_overrides=not hit.damage.base_knockback)
                    self.stats.setdefault("first_hit", self.ticks)

    def result(self):
        win = self.outcome.winner == self.player
        return Bout(dict(seed=self.job.seed, rival=self.job.rival, side=self.player, band=self.job.band,
                         armor=self.armor, kit=self.kit, rtt=self.rtt, ticks=self.ticks, win=win,
                         timeouts=self.outcome.reason is EndReason.TIMEOUT,
                         reward=0. if self.outcome.reason is EndReason.TRUNCATED else 1. if win else -1.,
                         starting_health=self.starting_health,
                         ending_health=tuple(self.scheduler.duel.server[i].damage.health
                                             for i in (self.player, 1-self.player)), stats=dict(self.stats)),
                    self.trajectory, self.extras)


def sample_actions(actor, inputs, clients, sampled):
    heads = actor.given(inputs, None)
    if sampled:
        draws = torch.tensor([[client.rng.random() for _ in heads] for client in clients], dtype=torch.float64)
        choices = torch.stack([torch.searchsorted(h.double().softmax(-1).cumsum(-1).contiguous(),
            draws[:, k:k+1].contiguous()).flatten().clamp_max(h.shape[-1]-1)
            for k, h in enumerate(heads)], -1)
    else:
        choices = torch.stack([h.argmax(-1) for h in heads], -1)
    return choices, selected_log_probs(heads, choices).sum(-1)


@torch.no_grad()
def play_cohort(games, *, profile=None):
    if profile is not None:
        begin = perf_counter()
    pending = {i: g.advance(profile) for i, g in enumerate(games)}
    if profile is not None:
        profile["reference_advance_s"] += perf_counter() - begin
    while pending:
        groups = {}
        for i, request in pending.items():
            if request:
                groups.setdefault(request[2].actor, []).append((i, request))
        pending = {}
        for actor, group in groups.items():
            if profile is not None:
                begin = perf_counter()
            inputs = torch.tensor([r[3] for _, r in group], dtype=torch.float32)
            choices, lp = sample_actions(actor, inputs, [r[2] for _, r in group], games[group[0][0]].sampled)
            if profile is not None:
                profile["v2_inference_s"] += perf_counter() - begin
                begin = perf_counter()
            for (i, request), decision, logp in zip(group, choices.tolist(), lp.tolist(), strict=True):
                p, obs, client, values = request
                games[i].submit(p, obs, client, values, tuple(decision), logp)
                pending[i] = games[i].advance(profile)
            if profile is not None:
                profile["reference_advance_s"] += perf_counter() - begin
    return [g.result() for g in games]
