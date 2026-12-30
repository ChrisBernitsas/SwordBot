"""Expanded Bedwars rollout collection over the reference Python scheduler."""

from collections import Counter, defaultdict, deque
from concurrent.futures import ProcessPoolExecutor, TimeoutError
from dataclasses import dataclass
from io import BytesIO
from multiprocessing import get_context
from random import Random
from time import perf_counter

import torch

from learning.action_study import FeedForward, StudyCollector
from learning.bedwars_mixed import DISTANCE_BANDS, HISTORICAL, MixedJob, reference_paths, transition_reward
from learning.bedwars_space import LOADOUT, OBSERVATION_SIZE, History, decode, head_sizes
from learning.curriculum_env import HEADS, Features, Match, controls
from learning.engagement_benchmark import DISTANCES, MOTION, rival_for
from learning.league_architecture import LeagueActor
from learning.league_critic import critic_features
from learning.packed_rollout import PackedCohort, pack, unpack
from learning.pilot import Decision, WIDTH
from learning.pilot_env import scenario
from learning.scripted_population import HOLDOUT_STYLES, PILOT_STYLES, TRAIN_STYLES, SparringOpponent
from physics.duel import TargetingYaw
from physics.equipment import FULL_DIAMOND
from physics.scheduler import SprintAction, Stage

MIXED_SCRIPTS = {**TRAIN_STYLES, **HOLDOUT_STYLES, **PILOT_STYLES}
CURRENT = "CurrentPolicy"

COHORT_SIZE = 6
SIZES = head_sizes()


class Historical:
    def __init__(self, model, seed, *, sampled=True):
        self.model = model
        self.sampled = sampled
        self.expanded = model.heads == SIZES
        self.features = History() if self.expanded else Features()
        self.older = (0.,) * 7
        self.random = torch.Generator().manual_seed(seed)
        self.hidden = None

    def encode(self, observation):
        values = self.features.encode(observation)
        if not self.expanded:
            values, self.older = (*values, *self.older, 0.), values[-7:]
        return values

    def uniforms(self):
        return torch.rand((1, len(self.model.heads)), dtype=torch.float64, generator=self.random)

    @torch.no_grad()
    def act(self, observation):
        values = self.encode(observation)
        if isinstance(self.model, LeagueActor):
            state, self.hidden = self.model.encode_sequence(torch.tensor([[values]]), self.hidden)
            uniforms = self.uniforms() if self.sampled else None
            choices = tuple(self.model.choose(state[:, 0], uniforms)[0][0].tolist())
        else:
            logits, _, _ = self.model(torch.tensor(values), None)
            choices = self.choose_legacy(logits)
        return self.apply(observation, choices)

    def choose_legacy(self, logits):
        heads = logits.split(self.model.heads)
        if self.sampled:
            return tuple(torch.multinomial(h.softmax(-1), 1, generator=self.random).item() for h in heads)
        return tuple(head.argmax().item() for head in heads)

    def apply(self, observation, choices):
        if self.expanded:
            self.features.record(choices)
            return decode(observation, choices)
        self.features.last_action = choices
        return controls(observation, choices)


@torch.no_grad()
def historical_batch(model, group):
    """Process one decision per independent rival at its actual input boundary."""
    if len(group) == 1:
        (rival, observation), = group
        return [rival.act(observation)]
    rows = torch.tensor([rival.encode(obs) for rival, obs in group])
    choices = historical_choices(model, [rival for rival, _ in group], rows).tolist()
    return [rival.apply(obs, tuple(pick)) for (rival, obs), pick in zip(group, choices, strict=True)]


def historical_choices(model, rivals, rows, *, batch_multinomial=False):
    """Sample existing archived policies with independent per-fight RNG streams."""
    if isinstance(model, LeagueActor):
        uniforms = torch.cat([rival.uniforms() for rival in rivals]) if rivals[0].sampled else None
        if model.recurrent:
            template = next((rival.hidden for rival in rivals if rival.hidden is not None), None)
            hidden = None if template is None else torch.cat([
                rival.hidden if rival.hidden is not None else torch.zeros_like(template) for rival in rivals
            ], dim=1)
            state, hidden = model.encode_sequence(rows[:, None], hidden)
            for rival, memory in zip(rivals, hidden.split(1, dim=1), strict=True):
                rival.hidden = memory.contiguous()
            state = state[:, 0]
        else:
            state, _ = model.encode_sequence(rows)
        choices = model.choose(state, uniforms)[0]
    else:
        heads = model(rows, None)[0].split(model.heads, dim=-1)
        if rivals[0].sampled:
            probabilities = [head.softmax(-1) for head in heads]
            if batch_multinomial:
                # CPU replacement=False, one draw uses exponential noise followed
                # by argmax. Keep each generator call the original head width.
                scores = torch.cat(probabilities,-1)
                noise = torch.empty_like(scores)
                for row, rival in zip(noise.unbind(),rivals,strict=True):
                    for head in row.split(model.heads):
                        head.exponential_(generator=rival.random)
                scores.div_(noise)
                choices = torch.stack([head.argmax(-1) for head in scores.split(model.heads, -1)],-1)
            else:
                columns = torch.empty((len(rivals),len(heads)), dtype=torch.int64)
                for i, rival in enumerate(rivals):
                    columns[i] = torch.cat([torch.multinomial(head[i], 1, generator=rival.random)
                                            for head in probabilities])
                choices = columns
        else:
            choices = torch.stack([head.argmax(-1) for head in heads], dim=-1)
    return choices


class DuelMatch(Match):
    def __init__(self, job, historical_models=(), current_rival=None, archived=None):
        self.behavior = None
        self.mixed = job if isinstance(job, MixedJob) else None
        if self.mixed is not None:
            self.init_mixed(job, historical_models, current_rival, archived)
            return
        seed, side, style, band, caps, yaw, momentum = job
        distance = DISTANCES["close" if band == "rehearsal" else band][0]
        kwargs = {}
        if band != "rehearsal":
            kwargs = dict(loadouts=(LOADOUT, LOADOUT), role_rtt_caps=caps)
        scheduler, opponent_seeds, self.rtt = scenario(
            seed, bool(side), caps[0], TargetingYaw.BODY, half_separation=tuple(x / 2 for x in distance),
            yaw_offset=yaw, approach_motion=MOTION[momentum], **kwargs)
        if style in ("FrozenV3", "FrozenV4"):
            rival = Historical(historical_models[int(style == "FrozenV4")], opponent_seeds[1])
        else:
            rival = rival_for(style, opponent_seeds[1])
        super().__init__(scheduler, side, getattr(rival, "act", rival), seed)
        self.historical = rival if isinstance(rival, Historical) else None
        self.band, self.style = band, style

    def init_mixed(self, job, historical_models, current_rival, archived):
        distance = tuple(d / 2 for d in DISTANCE_BANDS[job.band])
        budget = {} if job.tick_limit is None else {"max_ticks": job.tick_limit}
        scheduler, seeds, self.rtt = scenario(job.seed, bool(job.side), 0, TargetingYaw.BODY,
            half_separation=distance, yaw_offset=job.yaw, loadouts=job.loadouts(), role_rtt_ranges=job.rtt,
            equipment_override=job.equipment_override, **budget)
        if job.rival == CURRENT:
            if current_rival is None:
                raise ValueError("Current-policy matchup requires a frozen opponent snapshot")
            opponent = Historical(current_rival, seeds[1], sampled=job.rival_sampled)
        elif archived is not None and job.rival in archived:
            opponent = Historical(archived[job.rival], seeds[1], sampled=job.rival_sampled)
        elif job.rival in HISTORICAL:
            opponent = Historical(historical_models[HISTORICAL.index(job.rival)], seeds[1],
                                  sampled=job.rival_sampled)
        elif job.rival in MIXED_SCRIPTS:
            opponent = SparringOpponent(MIXED_SCRIPTS[job.rival], seeds[1])
        else:
            opponent = rival_for(job.rival, seeds[1])
        super().__init__(scheduler, job.side, getattr(opponent, "act", opponent), job.seed)
        self.historical = opponent if isinstance(opponent, Historical) else None
        self.band, self.style = job.band, job.rival
        self.initial_total = sum(self.starting_health)
        if job.record_behavior:
            self.behavior = Counter()
            self.last_tap = None
            own, rival = scheduler.duel.server[self.player], scheduler.duel.server[1 - self.player]
            self.armor_points = own.damage.armor_points, rival.damage.armor_points
            self.weapons = own.weapon.name, rival.weapon.name

    def record_input(self, action):
        if self.behavior is None:
            return action
        b = self.behavior
        movement = action.movement
        use_held = bool(action.right_click and action.right_click.held)
        b.update(decisions=1, left=movement.left, right=movement.right, forward=movement.forward,
                 backward=movement.back, jump_key=movement.jump, sneak_key=movement.sneak,
                 use_held=use_held, attack_while_use_held=bool(action.attack_presses and use_held))
        if action.attack_presses:
            if self.last_tap is not None:
                b["tap_gap_ticks"] += b["decisions"] - self.last_tap
                b["tap_gaps"] += 1
            self.last_tap = b["decisions"]
        return action

    def finish_tick(self, frame, shaping):
        super().finish_tick(frame, shaping)
        if self.behavior is None:
            return
        b = self.behavior
        for tick in frame.clients:
            if tick.player == self.player:
                movement = tick.state.movement
                takeoff = movement.jump_ticks == 10
                b.update(client_ticks=1, blocked_ticks=tick.state.blocking, takeoffs=takeoff,
                         sprint_takeoffs=takeoff and movement.sprinting, sprint_ticks=movement.sprinting)
        for hit in frame.server.attacks:
            if hit.intent.attacker == self.player and hit.damage.accepted:
                b.update(critical_hits=hit.damage.critical_eligible, sprint_hits=hit.damage.sprint_bonus,
                         overrides=not hit.damage.base_knockback)
                b.setdefault("first_hit_tick", frame.server.tick)
        for event in frame.packets:
            if (event.stage is Stage.GENERATED and event.packet.player == self.player
                    and isinstance(event.packet.payload, SprintAction)):
                b["sprint_starts" if event.packet.payload.active else "sprint_stops"] += 1

    def step_reward(self, dealt, received, own_health, shaping):
        if self.mixed is not None:
            return transition_reward(self.outcome, self.player, self.dealt - self.received, dealt - received,
                                     self.initial_total, scale=self.mixed.potential_scale)
        return super().step_reward(dealt, received, own_health, shaping)

    def result(self):
        result = dict(**super().result(), band=self.band, style=self.style, rtt=self.rtt,
                      starting_health=self.starting_health)
        if self.mixed is not None:
            result.update(stratum=self.mixed.stratum, armor=self.mixed.armor)
        if self.mixed is not None and self.mixed.equipment_focus is not None:
            own, other = self.mixed.equipment_override
            result.update(equipment_focus=self.mixed.equipment_focus,
                          armor=tuple("diamond" if armor == FULL_DIAMOND else "mixed" for armor, _ in (own, other)))
        if self.behavior is not None:
            result.update(behavior=dict(self.behavior), armor_points=self.armor_points, weapons=self.weapons)
        return result


class ReferenceCollector(StudyCollector):
    def __init__(self, policy, generator, check, joint, *, training=False, sampled=False, historical_models=(),
                 current_rival=None, archived=None, batch_rivals=False):
        super().__init__(policy, generator, check, joint, training=training, sampled=sampled)
        self.historical_models = historical_models
        self.current_rival = current_rival
        self.archived = archived
        self.batch_rivals = batch_rivals

    def advance_group(self, pending):
        if not self.batch_rivals:
            return super().advance_group(pending)
        started = perf_counter()
        active = list(enumerate(pending))
        completed = [None] * len(active)
        rival_time = scalar_time = 0.
        while active:
            groups = defaultdict(list)
            active_next = []
            for index, (match, exchange, action) in active:
                rival = match.historical
                if rival is None or getattr(rival.model, "recurrent", False):
                    # Scripted and recurrent rivals retain their original path.
                    before = self.profile["simulator_seconds"]
                    completed[index] = self.advance(match, exchange, action)
                    scalar_time += self.profile["simulator_seconds"] - before
                    continue
                while not match.outcome:
                    if exchange is None:
                        exchange = match.scheduler.step_inputs()
                    try:
                        player, _ = exchange.send(action)
                    except StopIteration as end:
                        match.finish_tick(end.value, self.training)
                        action = exchange = None
                        continue
                    if player == match.player:
                        completed[index] = exchange
                    else:
                        groups[rival.model, rival.sampled].append(
                            (index, match, exchange, rival, match.scheduler.observe(player)))
                    break
            for (model, _), entries in groups.items():
                began = perf_counter()
                actions = historical_batch(model, [(rival, obs) for _, _, _, rival, obs in entries])
                rival_time += perf_counter() - began
                self.profile["rival_batches"] += 1
                self.profile["rival_decisions"] += len(entries)
                active_next.extend((i, (match, exchange, action))
                                   for (i, match, exchange, _, _), action in zip(entries, actions, strict=True))
            active = active_next
        self.profile["rival_seconds"] += rival_time
        self.profile["simulator_seconds"] += perf_counter() - started - rival_time - scalar_time
        return completed

    def make_match(self, job):
        return DuelMatch(job, self.historical_models, self.current_rival, self.archived)

    def apply_controls(self, match, observation, executed):
        return match.record_input(super().apply_controls(match, observation, executed))


class ExpandedCollector(ReferenceCollector):
    def make_match(self, job):
        match = super().make_match(job)
        match.features = History()
        match.actions = [Counter() for _ in SIZES]
        return match

    def encode(self, match, observation):
        return match.features.encode(observation)

    def execute(self, match, observation, picked):
        return tuple(picked)

    def apply_controls(self, match, observation, executed):
        match.features.record(executed)
        return match.record_input(decode(observation, executed))


def collect_legacy(policy, sampler, rng, jobs_for, target, check, historical_models=()):
    collector = ExpandedCollector(policy, sampler, check, False, training=True, sampled=True,
                                  historical_models=historical_models)
    bouts, ticks = [], 0
    while ticks < target:
        batch = collector.collect(jobs_for(rng))
        bouts.extend(batch)
        ticks += sum(match.ticks for match in batch)
    return bouts, dict(collector.profile)


class SeededSampling:
    """The job seed drives the learner independently of other duels in its batch."""

    def make_match(self, job):
        match = super().make_match(job)
        match.action_rng = Random(match.sample_seed ^ 0x580C32EAF0CC5E61)
        return match

    def decide(self, heads, observations, hidden, updated, active):
        if not self.sampled:
            return super().decide(heads, observations, hidden, updated, active)
        logs = [head.log_softmax(-1) for head in heads]
        uniforms = torch.tensor([[match.action_rng.random() for match, _ in active] for _ in heads],
                                dtype=torch.float64)
        picks = [torch.searchsorted(log.double().exp().cumsum(-1).contiguous(),
                                    u[:, None].contiguous()).clamp_max(log.shape[-1] - 1)
                 for log, u in zip(logs, uniforms)]
        terms = sum(log.gather(1, index) for log, index in zip(logs, picks)).flatten()
        return torch.cat(picks, dim=1).tolist(), terms.tolist(), [None] * len(active)


class SeededCollector(SeededSampling, ExpandedCollector):
    pass


class CriticCollector(SeededCollector):
    def make_match(self, job):
        match = super().make_match(job)
        match.critic_inputs = []
        return match

    def encode(self, match, observation):
        match.critic_inputs.append(critic_features(match))
        return super().encode(match, observation)


class ArchitectureCollector(SeededCollector):
    def infer(self, features, hidden, observations, active):
        state, updated = self.policy.encode_sequence(features, hidden)
        uniforms = (torch.tensor([[match.action_rng.random() for _ in self.policy.heads]
                                  for match, _ in active], dtype=torch.float64) if self.sampled else None)
        choices, terms = self.policy.choose(state[:, 0], uniforms)
        return (choices.tolist(), terms.sum(-1).tolist(), [None] * len(active),
                self.policy.value(state).squeeze(-1), updated)

    def apply_controls(self, match, observation, executed):
        previous = getattr(match, "previous_architecture_controls", None)
        if match.behavior is not None:
            _, _, forward, strafe, jump, sprint, attack, sneak, use = executed
            match.behavior.update(forward_strafe=forward == 1 and strafe != 0,
                                  sprint_request=sprint, sprint_without_forward=sprint and forward != 1,
                                  sprint_jump_request=sprint and jump,
                                  jump_grounded=jump and observation.own.movement.on_ground,
                                  tap_while_blocking=attack and observation.own.blocking,
                                  transition=previous is not None)
            if previous is not None:
                match.behavior.update(locomotion_switch=any(previous[i] != executed[i] for i in (2, 3, 4, 5, 7)),
                                      sprint_request_switch=previous[5] != sprint,
                                      attack_switch=previous[6] != attack,
                                      use_switch=previous[8] != use)
        match.previous_architecture_controls = executed
        return super().apply_controls(match, observation, executed)


class ArchitectureCriticCollector(ArchitectureCollector, CriticCollector):
    pass


class SeededReferenceCollector(SeededSampling, ReferenceCollector):
    pass


@dataclass
class Episode:
    """Small IPC payload with the statistics and decisions PPO uses."""

    row: dict
    actions: list
    trajectory: list
    critic_inputs: list | None = None

    @property
    def ticks(self):
        return self.row["ticks"]

    def result(self):
        return self.row


def policy_snapshot(model, temperatures):
    buffer = BytesIO()
    state = (model.heads, model.encoder[0].in_features, temperatures, model.state_dict())
    if isinstance(model, LeagueActor):
        state += (model.architecture,)
    torch.save(state, buffer)
    return buffer.getvalue()


def mixed_reference_snapshots():
    """Load the two hash-verified opponents in the order used by MixedJob."""
    from learning.action_study import SIZE

    snapshots = []
    for path, heads, features in zip(reference_paths(), (HEADS, SIZES), (SIZE, OBSERVATION_SIZE + 8), strict=True):
        state = torch.load(path, weights_only=True, map_location="cpu")
        temperatures = state["temperatures"]
        with torch.random.fork_rng(devices=[]):
            model = FeedForward(heads, temperatures=temperatures, input_features=features)
        model.load_state_dict(state["policy"])
        snapshots.append(policy_snapshot(model, temperatures))
    return tuple(snapshots)


def load_snapshot(snapshot):
    heads, features, temperatures, weights, *architecture = torch.load(
        BytesIO(snapshot), map_location="cpu", weights_only=True)
    # Constructing a worker or serial snapshot must not advance the PPO shuffle RNG.
    with torch.random.fork_rng(devices=[]):
        if architecture:
            recurrent, conditional = architecture[0]
            model = LeagueActor(heads, input_features=features, temperatures=temperatures,
                                recurrent=recurrent, conditional=conditional)
        else:
            model = FeedForward(heads, input_features=features, temperatures=temperatures)
    model.load_state_dict(weights)
    return model.eval().requires_grad_(False)


class CohortRunner:
    def __init__(self, historical=()):
        self.historical = tuple(map(load_snapshot, historical))
        self.snapshot = self.policy = None
        self.archived = {}

    def set_policy(self, snapshot):
        if snapshot != self.snapshot:
            self.policy = load_snapshot(snapshot)
            self.snapshot = snapshot

    def collect(self, snapshot, jobs, check, archived=None, with_critic=False, *, batch_rivals=False, batch_size=COHORT_SIZE):
        self.set_policy(snapshot)
        models = {}
        for label, data in (archived or {}).items():
            cached = self.archived.pop(label, None)
            if cached is None or cached[0] != data:
                cached = (data, load_snapshot(data))
            self.archived[label] = cached
            models[label] = cached[1]
        while len(self.archived) > 16:
            del self.archived[next(iter(self.archived))]
        if isinstance(self.policy, LeagueActor):
            collector_type = ArchitectureCriticCollector if with_critic else ArchitectureCollector
        else:
            collector_type = CriticCollector if with_critic else SeededCollector
        collector = collector_type(self.policy, None, check, False, training=True, sampled=True,
                                   historical_models=self.historical, current_rival=self.policy, archived=models,
                                   batch_rivals=batch_rivals)
        collector.batch = batch_size
        episodes = []
        for match in collector.collect(jobs):
            # Feed-forward PPO uses a zero placeholder. League recurrence replays the
            # client-visible decision sequence, so hidden tensors need no IPC either.
            path = [(d.features, d.choices, d.log_prob, d.value, d.reward) for d in match.trajectory]
            episodes.append(Episode(match.result(), match.actions, path, getattr(match, "critic_inputs", None)))
        return episodes, dict(collector.profile)


    def evaluate(self, snapshot, jobs, sampled, check, rival_snapshot=None):
        self.set_policy(snapshot)
        if isinstance(self.policy, LeagueActor):
            collector_type = ArchitectureCollector
        else:
            collector_type = SeededCollector if self.policy.heads == SIZES else SeededReferenceCollector
        collector = collector_type(self.policy, None, check, False, sampled=sampled,
                                   historical_models=self.historical,
                                   current_rival=load_snapshot(rival_snapshot) if rival_snapshot else None)
        return [match.result() for match in collector.collect(jobs)]


def _worker_init(historical):
    global _worker_runner
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    _worker_runner = CohortRunner(historical)


def _no_check():
    pass


def _collect_on_worker(snapshot, jobs, archived, with_critic, batch_rivals, packed):
    episodes, stats = _worker_runner.collect(snapshot, jobs, _no_check, archived, with_critic,
                                              batch_rivals=batch_rivals)
    return (pack(episodes) if packed else episodes), stats


def _evaluate_on_worker(snapshot, jobs, sampled, rival_snapshot):
    return _worker_runner.evaluate(snapshot, jobs, sampled, _no_check, rival_snapshot)


def _result(future, check):
    while True:
        check()
        try:
            return future.result(timeout=.1)
        except TimeoutError:
            if future.done():
                return future.result()


def select_archived(jobs, archived):
    if not archived:
        return None
    selected = {}
    for job in jobs:
        if isinstance(job, MixedJob) and job.stratum == "historical":
            selected[job.rival] = archived[job.rival]
    return selected


class Rollouts:
    """Reuse processes across updates and commit the same cohort prefix in order."""

    def __init__(self, workers, historical=(), *, batch_rivals=False, packed=False):
        if type(workers) is not int or workers < 1:
            raise ValueError("rollout workers must be a positive integer")
        self.workers = workers
        self.batch_rivals = batch_rivals
        self.packed = packed
        self.local = CohortRunner(historical) if workers == 1 else None
        self.pool = (ProcessPoolExecutor(workers, mp_context=get_context("spawn"),
                                          initializer=_worker_init, initargs=(historical,))
                     if workers > 1 else None)

    def close(self):
        if self.pool is not None:
            self.pool.shutdown(wait=True, cancel_futures=True)

    def evaluate(self, snapshot, jobs, sampled, check, *, rival_snapshot=None):
        for start in range(0, len(jobs), self.workers * COHORT_SIZE):
            cohorts = [jobs[i:i + COHORT_SIZE] for i in range(
                start, min(len(jobs), start + self.workers * COHORT_SIZE), COHORT_SIZE)]
            check()
            if self.pool is None:
                yield from self.local.evaluate(snapshot, cohorts[0], sampled, check, rival_snapshot)
            else:
                futures = [self.pool.submit(_evaluate_on_worker, snapshot, cohort, sampled, rival_snapshot) for cohort in cohorts]
                for future in futures:
                    yield from _result(future, check)

    def collect(self, snapshot, scenario_rng, jobs_for, target, check, *, cohorts=None, archived=None, with_critic=False):
        if (cohorts is None) == (target is None) or (cohorts if cohorts is not None else target) < 1:
            raise ValueError("specify a positive tick target or cohort count")
        planner = Random()
        planner.setstate(scenario_rng.getstate())
        pending, episodes, profile = deque(), [], defaultdict(float)
        ticks, completed = 0, 0
        try:
            while (completed < cohorts if cohorts is not None else ticks < target):
                check()
                if self.pool is None:
                    jobs = tuple(jobs_for(planner))
                    selected = select_archived(jobs, archived)
                    batch, stats = self.local.collect(snapshot, jobs, check, selected, with_critic,
                                                      batch_rivals=self.batch_rivals)
                    state = planner.getstate()
                else:
                    capacity = self.workers if cohorts is None else min(self.workers, cohorts - completed)
                    while len(pending) < capacity:
                        jobs = tuple(jobs_for(planner))
                        selected = select_archived(jobs, archived)
                        future = self.pool.submit(_collect_on_worker, snapshot, jobs, selected, with_critic,
                                                  self.batch_rivals, self.packed)
                        pending.append((future, planner.getstate()))
                    future, state = pending[0]
                    batch, stats = _result(future, check)
                    pending.popleft()
                    if isinstance(batch, PackedCohort):
                        batch = unpack(batch, Episode)
                if not batch or not any(episode.ticks for episode in batch):
                    raise ValueError("expected complete duels in a rollout cohort")
                episodes.extend(batch)
                completed += 1
                ticks += sum(episode.ticks for episode in batch)
                for key, value in stats.items():
                    profile[key] += value
                scenario_rng.setstate(state)
        finally:
            # Do not let discarded lookahead spill into the next policy snapshot.
            for future, _ in pending:
                future.cancel()
            for future, _ in pending:
                if not future.cancelled():
                    # Surface failures in work that was actually accepted above.
                    # Speculative results and exceptions have no effect on the rollout.
                    future.exception()
        hidden = torch.zeros(WIDTH)
        for episode in episodes:
            episode.trajectory = [Decision(features, hidden, actions, log_prob, value, reward)
                                  for features, actions, log_prob, value, reward in episode.trajectory]
        return episodes, dict(profile)
