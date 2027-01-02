"""Persistent static-world V2 arenas with learner-decision-count PPO fragments."""

import ctypes as c
from collections import defaultdict
from dataclasses import astuple, dataclass, field, replace
from time import perf_counter

import numpy as np
import torch

from learning.bedwars_rollout import historical_batch, historical_choices
from learning.combat_space import ClickBudget
from learning.league_sequence_ppo import selected_log_probs
from learning.native_rollout import link_random, pack_command, training_setups, visible_state
from learning.nextgen_rollout import Game
from physics.duel import TargetingYaw
from physics.native_event_wave import (CombatSeed, Command, EventWave, Int, LEGACY_WIDTH, LinkRandom, NativeCombatRules, Plan,
                                       Deadline, PolicySpec, RandomState, Request, Span, State, Tile, Time, initial_state)
from physics.movement import FlatGround
from physics.terrain import Terrain
from physics.timing import ClientFrameClock

BYTE = c.c_uint8
FLOAT = c.c_float


class PoolClock(c.Structure):
    _fields_ = [("phase", Time), ("period", Time), ("jitter", Time), ("rng", RandomState)]


class PoolSchedule(c.Structure):
    _fields_ = [("client", PoolClock * 2), ("server_phase", Time), ("server_period", Time)]


class PoolInputs:
    """Compact reset recipes for the production scenario clock family."""

    def __init__(self, games, policy):
        self.policy = policy
        self.policy_spec = PolicySpec(policy.max_attack_presses, policy.clicks_per_second, policy.history)
        width = len(games)
        self.states = (State * width)()
        self.combat_seeds = (CombatSeed * width)()
        self.link_random = (LinkRandom * width)()
        self.plans = (Plan * width)()
        self.clocks = (PoolSchedule * width)()
        tiles = []
        for i, game in enumerate(games):
            scheduler = game.scheduler
            duel = scheduler.duel
            server = scheduler._server_clock
            config, world = duel._config, duel._world
            if (game.ticks or duel.outcome is not None or duel._config.targeting_yaw != TargetingYaw.BODY
                    or type(world) not in (FlatGround, Terrain) or config.max_ticks is None
                    or server.intervals_ns or server.jitter_ns
                    or scheduler._delay_ns is not None):
                raise ValueError("pool requires fresh static-world body-yaw duels with fixed server clocks and finite deadlines")
            clock = self.clocks[i]
            clock.server_phase, clock.server_period = server.phase_ns, server.period_ns
            for p, client in enumerate(scheduler._client_clocks):
                if (not isinstance(client, ClientFrameClock) or client.frames.intervals_ns
                        or client.stall_probability and client.stall_ns):
                    raise ValueError("pool requires regular jittered client frame clocks")
                spec = client.frames
                clock.client[p] = PoolClock(spec.phase_ns, spec.period_ns, spec.jitter_ns,
                                            RandomState.from_random(scheduler._frame_rngs[p]))
            setups = training_setups(scheduler)
            links = scheduler._links
            jitter = tuple((link.outbound_jitter_ns, link.inbound_jitter_ns) for link in links)
            self.states[i] = initial_state(setups)
            self.combat_seeds[i] = CombatSeed.from_setups(setups, game.job.seed, ((None, None),)*2, jitter)
            self.link_random[i] = link_random(scheduler)
            plan = self.plans[i]
            plan.deadlines = Span(0, duel._config.max_ticks)
            plan.floor, plan.slipperiness = world.height, world.slipperiness
            plan.end = Deadline.TRUNCATE if config.administrative_limit else Deadline.LEGACY_TIMEOUT
            if isinstance(world, Terrain):
                plan.terrain, plan.void_y = True, world.void_y
                plan.platforms = Span(len(tiles), len(world.solids))
                tiles.extend(Tile(*b.minimum, *b.maximum) for b in world.solids)
            plan.outbound[:] = [link.outbound_ns for link in links]
            plan.inbound[:] = [link.inbound_ns for link in links]
            plan.first_player = scheduler._client_order[0]
            plan.tracker = 2
            plan.combat = 1
            plan.combat_rules = NativeCombatRules(*astuple(config.combat_rules))
        self.tiles = (Tile * len(tiles))(*tiles)


class NativeArenaPool(EventWave):
    """One native allocation per pool. A reset replaces only the selected slots."""

    def __init__(self, library, inputs):
        super().__init__(library, inputs)
        self.width = len(inputs.states)
        try:
            self.lib.swordbot_wave_reset_slots.argtypes = [c.c_void_p, c.POINTER(Int), c.POINTER(State),
                c.POINTER(Plan), c.POINTER(CombatSeed), c.POINTER(LinkRandom), c.POINTER(PoolSchedule),
                c.POINTER(Int), c.c_size_t, c.POINTER(Tile), c.c_size_t]
            self.lib.swordbot_wave_ready_pool.argtypes = [c.c_void_p, c.POINTER(BYTE), c.POINTER(Int), c.POINTER(c.POINTER(Request)), c.POINTER(c.POINTER(Int)),
                c.POINTER(c.POINTER(FLOAT)), c.POINTER(c.POINTER(BYTE))]
            self.lib.swordbot_wave_ready_pool.restype = c.c_int64
            self.lib.swordbot_wave_submit_pool.argtypes = [c.c_void_p, c.POINTER(Int),
                c.POINTER(Command), c.POINTER(BYTE), c.c_size_t]
            self.lib.swordbot_wave_status.argtypes = [c.c_void_p, c.POINTER(Int), c.POINTER(Int)]
            self.lib.swordbot_wave_status.restype = None
            self.lib.swordbot_wave_sample.argtypes = [c.POINTER(FLOAT), c.POINTER(FLOAT),
                                                     c.POINTER(c.c_double), Int, c.c_size_t,
                                                     c.POINTER(Int), c.POINTER(FLOAT)]
            self.lib.swordbot_wave_sample.restype = None
        except AttributeError as exc:
            self.close()
            raise ValueError("rebuild the native library with resident pool support") from exc
        self.commands = (Command * self.width)()
        self.dispatch = (BYTE * self.width)()
        self.dispatch_array = np.ctypeslib.as_array(self.dispatch)
        self.choices = torch.empty((self.width, 9), dtype=torch.int32)
        self._choice_ptr = c.cast(self.choices.data_ptr(), c.POINTER(Int))
        self._picks = torch.empty_like(self.choices)
        self._logp = torch.empty(self.width)
        self._picks_ptr = c.cast(self._picks.data_ptr(), c.POINTER(Int))
        self._logp_ptr = c.cast(self._logp.data_ptr(), c.POINTER(FLOAT))
        self._requests = c.POINTER(Request)()
        self._routes = c.POINTER(Int)()
        self._visible = c.POINTER(FLOAT)()
        self._mask = c.POINTER(BYTE)()
        self._ticks = (Int * self.width)()
        self._outcomes = (Int * self.width)()

    def reset(self, slots, inputs, caps):
        if len(slots) != len(inputs.states) or len(set(slots)) != len(slots) or len(caps) != 2 * len(slots):
            raise ValueError("expected unique reset slots, initial states and two caps per slot")
        result = self.lib.swordbot_wave_reset_slots(self.handle, (Int * len(slots))(*slots), inputs.states,
            inputs.plans, inputs.combat_seeds, inputs.link_random, inputs.clocks,
            (Int * len(caps))(*caps), len(slots), inputs.tiles, len(inputs.tiles))
        self._check_count(result)
        if not result:
            raise ValueError("invalid pool reset or pending inputs")

    def frontier(self, active, seats):
        count = self.lib.swordbot_wave_ready_pool(self.handle, active, seats.ctypes.data_as(c.POINTER(Int)), c.byref(self._requests), c.byref(self._routes), c.byref(self._visible), c.byref(self._mask))
        self._check_count(count)
        self._request_count = self._policy_count = count
        if not count:
            return None
        width = self.inputs.policy.features
        actions = self.inputs.policy.sizes[6]
        routes = np.ctypeslib.as_array(self._routes, shape=(count * 2,)).reshape(count, 2)
        visible = torch.from_numpy(np.ctypeslib.as_array(self._visible, shape=(count * width,))).view(count, width)
        mask = torch.from_numpy(np.ctypeslib.as_array(self._mask, shape=(count * actions,))).view(count, actions)
        legacy, critic = self.ppo_rows()
        return routes, torch.cat((legacy, visible, mask), dim=1), critic

    def sample(self, logits, mask, draws):
        """Borrow reusable output rows until the next inference group."""
        n = len(logits)
        self.lib.swordbot_wave_sample(c.cast(logits.data_ptr(), c.POINTER(FLOAT)),
            c.cast(mask.data_ptr(), c.POINTER(FLOAT)),
            c.cast(draws.data_ptr(), c.POINTER(c.c_double)) if draws is not None else None,
            self.inputs.policy.max_attack_presses, n, self._picks_ptr, self._logp_ptr)
        return self._picks[:n], self._logp[:n]

    def submit_frontier(self):
        result = self.lib.swordbot_wave_submit_pool(self.handle, self._choice_ptr, self.commands,
                                                   self.dispatch, self._policy_count)
        self._check_count(result)
        if not result:
            raise RuntimeError("resident pool received an invalid action")
        self._request_count = self._policy_count = 0

    def status(self):
        self.lib.swordbot_wave_status(self.handle, self._ticks, self._outcomes)
        return np.ctypeslib.as_array(self._ticks), np.ctypeslib.as_array(self._outcomes)


class Draws:
    """Bulk Python Random draws, preserving each duel/player's original stream."""

    block = 32

    def __init__(self, rng, heads):
        self.random = rng.random
        self.heads = heads
        self.offset = self.block

    def next(self):
        if self.offset == self.block:
            self.values = np.fromiter((self.random() for _ in range(self.block * self.heads)),
                                      dtype=np.float64, count=self.block * self.heads).reshape(self.block, self.heads)
            self.offset = 0
        row = self.values[self.offset]
        self.offset += 1
        return row


@dataclass
class ArenaAssignment:
    game: Game
    caps: tuple[int, int]
    cap_reference: bool = False


@dataclass
class Fragment:
    features: torch.Tensor
    critic_inputs: torch.Tensor
    choices: torch.Tensor
    log_probs: torch.Tensor
    rewards: torch.Tensor
    terminal: torch.Tensor
    next_features: torch.Tensor
    next_critic: torch.Tensor
    bootstrap: torch.Tensor
    ticks: int
    completed: list[dict]
    truncations: list[tuple[int, int, torch.Tensor, torch.Tensor]] = field(default_factory=list)

    @property
    def lengths(self):
        cuts = self.terminal.clone()
        cuts[:, -1] = True
        ends = cuts.flatten().nonzero().flatten().add(1)
        return ends.diff(prepend=ends.new_zeros(1)).tolist()


def infer(actor, values, draws, device, log_rows):
    """Actor forward can be offloaded. CPU sampling retains seeded FP64 draws."""
    heads = actor.given(values.to(device), None)
    if device != "cpu":
        heads = tuple(h.cpu() for h in heads)
    if draws is None:
        picks = torch.stack([h.argmax(-1) for h in heads], -1)
    else:
        picks = torch.stack([
            torch.searchsorted(h.double().softmax(-1).cumsum(-1).contiguous(),
                               draws[:, j:j+1].contiguous()).flatten().clamp_max(h.shape[-1]-1)
            for j, h in enumerate(heads)], -1)
    logp = selected_log_probs(tuple(h[log_rows] for h in heads), picks[log_rows]).sum(-1)
    return picks, logp


class FragmentCollector:
    """Keep clocks, feedback history, RNG and packet state across learner updates."""

    def __init__(self, library, actor, width, make_assignment, *, sampled=True, fast_sample=True, native_history=True, profile=None, batch_multinomial=True):
        if width < 1 or actor.arm != "D":
            raise ValueError("the fragment collector expects a positive width and an independent V2 actor")
        self.library, self.actor, self.spec = library, actor, actor.spec
        self.make_assignment = make_assignment
        self.sampled, self.fast_sample, self.native_history = sampled, fast_sample, native_history
        self.batch_multinomial = batch_multinomial
        self.terrain_radius = getattr(actor, "terrain_radius", None)
        self.multiscale = getattr(actor, "multiscale", None) is not None
        self.profile = defaultdict(float) if profile is None else profile
        self.games = [None] * width
        self.draws = [[None, None] for _ in range(width)]
        self.armors = [None] * width
        self.seats = np.empty(width, dtype=np.int32)
        self.caps = [None] * width
        self.reference_budgets = [None] * width
        self.serial = np.zeros(width, dtype=np.int64)
        self._carried_ticks = 0
        self.wave = None
        self._reset(tuple(range(width)))

    def _reset(self, slots):
        start = perf_counter()
        games, caps = [], []
        for slot in slots:
            assignment = self.make_assignment(slot, int(self.serial[slot]))
            g = assignment.game
            if any(not isinstance(cap, int) or not 1 <= cap <= 30 for cap in assignment.caps):
                raise ValueError("resident experiments use rolling limits in [1, 30]")
            for client in g.players.values():
                if getattr(client.actor, "terrain_radius", self.terrain_radius) != self.terrain_radius:
                    raise ValueError("terrain actors in a pool must share the learner's voxel radius")
                if getattr(client.actor, "multiscale", None) is not None and not self.multiscale:
                    raise ValueError("multiscale opponents require multiscale pool observations")
            other = 1 - g.player
            self.reference_budgets[slot] = (
                ClickBudget(replace(self.spec, clicks_per_second=assignment.caps[other]))
                if assignment.cap_reference and other not in g.players else None)
            self.serial[slot] += 1
            games.append(g)
            self.armors[slot] = tuple(p.armor for p in g.scheduler.duel.clients)
            self.games[slot], self.seats[slot], self.caps[slot] = g, g.player, assignment.caps
            self.draws[slot] = [Draws(g.players[p].rng, len(self.spec.sizes)) if p in g.players else None
                                for p in (0, 1)]
            caps.extend(assignment.caps)
        inputs = PoolInputs(games, self.spec)
        # C++ owns each duel from here. Python retains routing and result metadata.
        for game in games:
            game.scheduler = None
        if self.wave is None:
            self.wave = NativeArenaPool(self.library, inputs)
        self.wave.reset(slots, inputs, caps)
        self.profile["initialization_s"] += perf_counter() - start

    def close(self):
        if self.wave is not None:
            self.wave.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def reference_command(self, index, slot, action, observation):
        budget = self.reference_budgets[slot]
        if budget is not None:
            action = budget.limit_taps(self.wave._requests[index].time, action)
        self.wave.commands[index] = pack_command(action, observation)

    @torch.no_grad()
    def collect(self, length, *, output=None):
        """Return exactly width × length decisions and the next learner states.

        Timeouts retain the existing scored -1 reward. A fragment cut carries no
        terminal reward. The next decision is parked without sampling or applying it.
        """
        if length < 1:
            raise ValueError("expected a positive fragment length")
        wave = self.wave
        width = wave.width
        shape = (width, length)
        feature_width = LEGACY_WIDTH + self.spec.features + self.spec.sizes[6]
        combat_width = feature_width
        if self.terrain_radius is not None:
            feature_width += self.actor.voxels
        def buffer(name, dimensions, dtype=torch.float32, *, clear=False):
            target = torch.empty(dimensions, dtype=dtype) if output is None else output[name]
            if target.shape != dimensions or target.dtype != dtype:
                raise ValueError(f"incorrect rollout buffer shape or dtype: {name}")
            return target.zero_() if clear else target

        features = buffer("features", (*shape, feature_width))
        critic = buffer("critic_inputs", (*shape, 3))
        choices = buffer("choices", (*shape, len(self.spec.sizes)), torch.long)
        logp = buffer("log_probs", shape)
        reward = buffer("rewards", shape, clear=True)
        terminal = buffer("terminal", shape, torch.bool, clear=True)
        next_features = buffer("next_features", (width, feature_width), clear=True)
        next_critic = buffer("next_critic", (width, 3), clear=True)
        bootstrap = buffer("bootstrap", (width,), torch.bool, clear=True)
        active = (BYTE * width)(*([1] * width))
        running = np.ctypeslib.as_array(active)
        count = np.zeros(width, dtype=np.int64)
        last = np.full(width, -1, dtype=np.int64)
        completed = []
        truncations = []
        total_ticks = 0
        while running.any():
            start = perf_counter()
            frontier = wave.frontier(active, self.seats)
            self.profile["native_s"] += perf_counter() - start
            if frontier is not None and self.terrain_radius is not None:
                routes, rows, extras = frontier
                start = perf_counter()
                terrain = [torch.from_numpy(wave.voxels(self.terrain_radius))]
                if self.multiscale:
                    terrain.append(torch.from_numpy(wave.multiscale()))
                frontier = routes, torch.cat((rows, *terrain), -1), extras
                self.profile["terrain_encode_s"] += perf_counter() - start
            ticks, outcomes = wave.status()
            resets = np.flatnonzero(running & (outcomes != -2))
            if len(resets):
                if frontier is not None:
                    routes, rows, extras = frontier
                    for j in np.flatnonzero(outcomes[routes[:, 0]] == -3):
                        i = int(routes[j, 0])
                        if last[i] >= 0:
                            truncations.append((i, int(last[i]), rows[j].clone(), extras[j].clone()))
                for i in resets:
                    g, winner = self.games[i], outcomes[i]
                    win = winner == g.player
                    if last[i] >= 0:
                        reward[i, last[i]] = 0. if winner == -3 else 1. if win else -1.
                        terminal[i, last[i]] = True
                    completed.append(dict(seed=g.job.seed, side=g.player, rival=g.job.rival, band=g.job.band,
                                          armor=g.armor, rtt=g.rtt, cps=self.caps[i][g.player],
                                          win=bool(win), timeouts=bool(winner == -1), draw=bool(winner == -4),
                                          ticks=int(ticks[i]), **({"truncated": True} if winner == -3 else {})))
                    if getattr(g, "record_caps", False):
                        completed[-1]["opponent_cps"] = self.caps[i][1-g.player]
                    if hasattr(g,"terrain_course"):
                        completed[-1]["terrain_course"] = g.terrain_course
                    total_ticks += int(ticks[i])
                last[resets] = -1
                running[resets[count[resets] == length]] = 0
            else:
                resets = ()
            resets = [int(i) for i in resets if running[i]]
            if frontier is None:
                if resets:
                    self._reset(resets)
                elif running.any():
                    raise RuntimeError("resident pool could not find a decision or terminal")
                continue
            start = perf_counter()
            routes, rows, extras = frontier
            arenas, players = routes.T
            own = players == self.seats[arenas]
            cutoff = outcomes[arenas] == -3
            done = own & ~cutoff & (count[arenas] == length)
            wave.dispatch_array[:len(routes)] = (done | cutoff).astype(np.uint8) * 2
            if done.any():
                indices = arenas[done].astype(np.int64)
                next_features[indices] = rows[done]
                next_critic[indices] = extras[done]
                bootstrap[indices] = True
                running[indices] = 0
            v2, historical, native_historical = defaultdict(list), defaultdict(list), defaultdict(list)
            # Learner requests share one actor. Resolve objects only on opponent lanes.
            v2[self.actor] = np.flatnonzero(own & ~done & ~cutoff)
            v2_rivals = defaultdict(list)
            for j in np.flatnonzero(~own):
                i, player = routes[j]
                g = self.games[i]
                client = g.players.get(player)
                if client is not None:
                    v2_rivals[client.actor].append(j)
                    continue
                old = g.historical
                if self.native_history and self.reference_budgets[i] is None and old is not None and old.expanded:
                    wave.dispatch[j] = 3
                    native_historical[old.model].append((j,old))
                    continue
                wave.dispatch[j] = 1
                obs = visible_state(wave._requests[j], self.armors[i])
                if g.historical is not None:
                    historical[g.historical.model].append((j, g.historical, obs))
                else:
                    self.reference_command(j, i, g.rival(obs), obs)
            for actor, ids in v2_rivals.items():
                if actor is self.actor:
                    v2[actor] = np.concatenate((v2[actor], ids))
                else:
                    v2[actor] = np.asarray(ids, dtype=np.int64)
            self.profile["dispatch_s"] += perf_counter() - start
            for actor, ids in v2.items():
                if not len(ids):
                    continue
                start = perf_counter()
                slots, seats = arenas[ids], players[ids]
                is_learner = own[ids]
                draws = (torch.from_numpy(np.stack([self.draws[i][p].next() for i, p in zip(slots, seats)]))
                         if self.sampled else None)
                self.profile["sampling_inputs_s"] += perf_counter() - start
                start = perf_counter()
                terrain = hasattr(actor, "terrain_radius")
                inputs = rows[ids, :combat_width + getattr(actor, "voxels", 0)]
                if self.fast_sample and actor.arm == "D" and not terrain:
                    sizes = self.spec.sizes
                    logits = actor.policy.output(actor.policy.encoder(inputs[:, LEGACY_WIDTH:-sizes[6]]))
                    picks, likelihood = wave.sample(logits, inputs[:, -sizes[6]:].contiguous(), draws)
                    lp = likelihood[is_learner]
                else:
                    picks, lp = infer(actor, inputs, draws, "cpu", torch.from_numpy(is_learner))
                self.profile["v2_inference_s"] += perf_counter() - start
                start = perf_counter()
                wave.choices[ids] = picks.to(torch.int32)
                if is_learner.any():
                    kept = ids[is_learner]
                    i, position = slots[is_learner].astype(np.int64), count[arenas[kept]]
                    features[i, position] = rows[kept]
                    critic[i, position] = extras[kept]
                    choices[i, position] = picks[is_learner].long()
                    logp[i, position] = lp
                    last[i] = position
                    count[i] += 1
                self.profile["packing_s"] += perf_counter() - start
            for model, group in native_historical.items():
                start = perf_counter()
                ids, rivals = zip(*group, strict=True)
                indices = list(ids)
                picks = historical_choices(model,rivals,rows[indices,:LEGACY_WIDTH],
                                           batch_multinomial=self.batch_multinomial)
                wave.choices[indices] = picks.to(torch.int32)
                self.profile["historical_inference_s"] += perf_counter() - start
            for model, group in historical.items():
                start = perf_counter()
                actions = historical_batch(model, [(rival, obs) for _, rival, obs in group])
                for (j, _, obs), action in zip(group, actions, strict=True):
                    self.reference_command(j, arenas[j], action, obs)
                self.profile["historical_inference_s"] += perf_counter() - start
            start = perf_counter()
            wave.submit_frontier()
            self.profile["native_s"] += perf_counter() - start
            if resets:
                self._reset(resets)
        ticks, outcomes = wave.status()
        running_ticks = int(ticks[outcomes == -2].sum())
        steps = total_ticks + running_ticks - self._carried_ticks
        self._carried_ticks = running_ticks
        if not np.all(count == length) or steps < 0:
            raise RuntimeError("fragment decision or server tick accounting failed")
        # A terminal slot parked at the cutoff starts fresh on the next collection.
        at_end = np.flatnonzero(outcomes != -2).tolist()
        if at_end:
            self._reset(at_end)
        return Fragment(features, critic, choices, logp, reward, terminal, next_features,
                        next_critic, bootstrap, steps, completed, truncations)
