"""Optional native V2 collection. The reference Game owns public scenario semantics."""

import ctypes as c
from collections import defaultdict
from dataclasses import replace
from itertools import chain, takewhile
from time import perf_counter

import torch

from learning.bedwars_rollout import historical_batch
from learning.bedwars_train import FEATURES
from learning.nextgen_rollout import Bout, sample_actions
from learning.pilot import Decision
from physics.damage import Weapon
from physics.duel import ClientState, Observation, OpponentView, PlayerSetup
from physics.native_event_wave import Command, EventWave, Fixture, LEGACY_WIDTH, LinkRandom, WaveInputs

WEAPONS = tuple(Weapon)


def training_setups(scheduler):
    duel = scheduler.duel
    return tuple(PlayerSetup(a.movement, b.damage, b.weapon, b.yaw, b.pitch,
                             b.fall_distance, b.velocity, b.armor, b.sharpness)
                 for a, b in zip(duel.clients, duel.server, strict=True))


def link_random(scheduler):
    return LinkRandom.from_streams(tuple(
        (scheduler._link_rngs[p, True], scheduler._link_rngs[p, False], scheduler._swing_rngs[p])
        for p in (0, 1)))


def fixture(game):
    """Materialize initial settings and clock schedules for a fresh reference Game."""
    scheduler = game.scheduler
    duel = scheduler.duel
    if game.ticks or duel.outcome is not None:
        raise ValueError("native collection requires a fresh game")
    config = duel._config
    if config.terrain is not None or config.max_ticks is None or config.administrative_limit:
        raise ValueError("the sustained V2 collector requires finite legacy flat-ground duels")
    now = scheduler._next_server
    deadlines = []
    for i in range(config.max_ticks):
        deadlines.append(now)
        now += scheduler._server_clock.interval_after(i, scheduler._server_rng)
    frames = tuple(tuple(takewhile(lambda f: f[0] <= deadlines[-1], chain((first,), frames)))
                   for first, frames in zip(scheduler._next_frame, scheduler._client_frames, strict=True))
    links = scheduler._links
    return Fixture.fight(training_setups(scheduler), frames, tuple(deadlines),
                         seed=game.job.seed, world=duel._world,
                         targeting=config.targeting_yaw, combat_rules=config.combat_rules, first_player=scheduler._client_order[0],
                         outbound=tuple(link.outbound_ns for link in links),
                         inbound=tuple(link.inbound_ns for link in links),
                         jitter=tuple((link.outbound_jitter_ns, link.inbound_jitter_ns) for link in links),
                         link_random=link_random(scheduler))


def visible_state(request, armors):
    p, v = request, request.remote
    own = ClientState(p.local.movement(), p.health, WEAPONS[p.own_weapon], p.own_yaw, p.own_pitch,
                      bool(p.blocking), p.own_hurt, p.miss, bool(p.sent_sprint), p.head,
                      armors[p.player], bool(p.sent_sneak), p.right_delay, bool(p.replaced))
    other = OpponentView(tuple(v.feet), v.yaw, v.pitch, bool(v.grounded), bool(v.sprinting),
                         WEAPONS[p.remote_weapon], bool(p.remote_blocking), p.remote_hurt, v.head,
                         armors[1-p.player], bool(v.sneaking))
    return Observation(own, other)


@torch.no_grad()
def play_native(library, games, *, profile=None):
    """Return complete, arena-ordered PPO rollouts with per-duel sampling streams."""
    if not games:
        return []
    if any(not g.training or g.measure for g in games):
        raise ValueError("native collection expects training games without evaluation-only metrics")
    spec = games[0].players[games[0].player].actor.spec
    sampled = games[0].sampled
    if FEATURES != LEGACY_WIDTH or any(
        g.sampled != sampled or any(c.actor.arm not in ("C", "D") or c.actor.spec != spec for c in g.players.values())
        for g in games
    ):
        raise ValueError("native wave requires a shared V2 action schema and inference mode")
    profile = defaultdict(float) if profile is None else profile
    begin = perf_counter()
    armors = [tuple(p.armor for p in g.scheduler.duel.clients) for g in games]
    inputs = WaveInputs([fixture(g) for g in games], policy=spec)
    limit = max(g.job.tick_limit or 300 for g in games)
    decisions = [[] for _ in games]
    indices = [[] for _ in games]
    chunks, extra_chunks = [], []
    offset = 0
    with EventWave(library, inputs) as wave:
        profile["setup_s"] += perf_counter() - begin
        while True:
            begin = perf_counter()
            n, requests, visible, mask = wave.ready_policy(limit)
            profile["native_s"] += perf_counter() - begin
            if not n:
                break
            begin = perf_counter()
            legacy, critic = wave.ppo_rows()
            choices = torch.zeros((n, len(spec.sizes)), dtype=torch.int32)
            commands, scripted = (Command * n)(), (c.c_uint8 * n)()
            v2, historical = defaultdict(list), defaultdict(list)
            for i in range(n):
                r = requests[i]
                g = games[r.arena]
                if r.player in g.players:
                    client = g.players[r.player]
                    v2[client.actor].append((i, r.arena, r.player == g.player, client))
                    continue
                scripted[i] = 1
                obs = visible_state(r, armors[r.arena])
                if g.historical is not None:
                    historical[g.historical.model].append((i, g.historical, obs))
                else:
                    action = g.rival(obs)
                    commands[i] = pack_command(action, obs)
            profile["dispatch_s"] += perf_counter() - begin
            for actor, group in v2.items():
                begin = perf_counter()
                ids, arenas, learner, clients = zip(*group)
                row_ids = torch.tensor(ids)
                rows = torch.cat((legacy[row_ids], visible[row_ids], mask[row_ids]), dim=1)
                picks, logp = sample_actions(actor, rows, clients, sampled)
                choices[row_ids] = picks.to(torch.int32)
                profile["v2_inference_s"] += perf_counter() - begin
                begin = perf_counter()
                selected = [j for j, own in enumerate(learner) if own]
                if selected:
                    packed = torch.tensor(selected)
                    chunks.append(rows[packed])
                    extra_chunks.append(critic[row_ids[packed]])
                    for j, pick, lp in zip(selected, picks[packed].tolist(), logp[packed].tolist(), strict=True):
                        arena = arenas[j]
                        indices[arena].append(offset)
                        decisions[arena].append(Decision(None, None, tuple(pick), lp, 0.))
                        offset += 1
                profile["trajectory_s"] += perf_counter() - begin
            for model, group in historical.items():
                begin = perf_counter()
                pairs = [(rival, obs) for _, rival, obs in group]
                actions = historical_batch(model, pairs)
                for (i, _, obs), action in zip(group, actions, strict=True):
                    commands[i] = pack_command(action, obs)
                profile["historical_inference_s"] += perf_counter() - begin
            begin = perf_counter()
            wave.submit_policy(choices, commands=commands, scripted=scripted)
            profile["native_s"] += perf_counter() - begin
        begin = perf_counter()
        outcomes, damage = wave.combat_states()
        ticks = wave.ticks()
    if any(winner == -2 for winner in outcomes):
        raise RuntimeError("native rollout ended before all terminal states")
    rows = torch.cat(chunks) if chunks else torch.empty((0, FEATURES + spec.features + spec.sizes[6]))
    extras = torch.cat(extra_chunks) if extra_chunks else torch.empty((0, 3))
    bouts = []
    for i, (g, winner, tick) in enumerate(zip(games, outcomes, ticks, strict=True)):
        own = g.player
        reward = 1. if winner == own else -1.
        trajectory = decisions[i]
        if trajectory:
            trajectory[-1].reward = reward
        ids = torch.tensor(indices[i], dtype=torch.long)
        bouts.append(Bout(dict(seed=g.job.seed, rival=g.job.rival, side=own, band=g.job.band, armor=g.armor,
                               kit=g.kit, rtt=g.rtt, ticks=tick, win=winner == own, timeouts=winner == -1,
                               reward=reward, starting_health=g.starting_health,
                               ending_health=(damage[2*i+own].health, damage[2*i+1-own].health), stats={}),
                          trajectory, extras[ids], rows[ids]))
    profile["trajectory_s"] += perf_counter() - begin
    return bouts


def pack_command(action, obs):
    if action.yaw is None or action.pitch is None:
        action = replace(action, yaw=obs.own.yaw if action.yaw is None else action.yaw,
                         pitch=obs.own.pitch if action.pitch is None else action.pitch)
    return Command.combat(action)
