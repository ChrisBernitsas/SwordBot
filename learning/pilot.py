"""Bounded, reproducible recurrent PPO pilot against the local reference simulator."""

import argparse
from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path
import platform
from random import Random
import statistics
import subprocess
import time

import torch
from torch import nn

from learning.pilot_env import FEATURES, HEADS, MAX_TICKS, SCHEMA, Features, play, tactics
from physics.duel import TargetingYaw
from physics.scripted import ScriptedOpponent

WIDTH = 32
CHUNK = 32
ROLLOUT = 2048
EPOCHS = 3
GAMMA, GAE, CLIP, ENTROPY, LR = .995, .95, .2, .01, 3e-4
TRAIN_SEEDS = (204, 519, 871)
VALIDATION = 17_300_000
HELD_OUT = 27_800_000
CHECKPOINT_INTERVAL = 30_000
SHAPING = .30


class Policy(nn.Module):
    def __init__(self, features=FEATURES, heads=HEADS, *, scripted_prior=True):
        super().__init__()
        self.heads = heads
        self.encoder = nn.Sequential(nn.Linear(features, WIDTH), nn.Tanh())
        self.memory = nn.GRU(WIDTH, WIDTH, batch_first=True)
        self.logits = nn.Linear(WIDTH, sum(heads))
        self.value = nn.Linear(WIDTH, 1)
        if scripted_prior:
            with torch.no_grad():
                self.logits.weight.zero_()
                self.logits.bias.copy_(torch.tensor([1.4, 0., 0., 1.4, 0., 0., 0., 1.4, 0., 0.]))

    def forward(self, features, hidden):
        states, next_hidden = self.memory(self.encoder(features), hidden)
        return self.logits(states), self.value(states).squeeze(-1), next_hidden


@dataclass
class Decision:
    features: tuple
    hidden: torch.Tensor
    choices: tuple
    log_prob: float
    value: float
    reward: float = 0.0
    active_heads: tuple | None = None


class Controller:
    """Consumes a client observation and features derived from its own controls."""

    def __init__(self, policy, seed, trajectory=None, exploration=None, *, audit=None, profile=None):
        self.policy = policy
        self.reference = ScriptedOpponent("Medium", seed=seed)
        self.features = Features()
        self.hidden = torch.zeros(1, 1, WIDTH)
        self.trajectory = trajectory
        self.exploration = exploration
        self.audit = audit
        self.profile = profile

    @torch.no_grad()
    def act(self, observation):
        start = time.perf_counter() if self.profile is not None else 0
        reference = self.reference.act(observation)
        features = self.features.encode(observation, reference)
        if self.profile is not None:
            self.profile["features"] += time.perf_counter() - start
            start = time.perf_counter()
        hidden = self.hidden
        logits, value, self.hidden = self.policy(torch.tensor([[features]], dtype=torch.float32), hidden)
        heads = logits.reshape(-1).split(HEADS)
        if self.trajectory is None and self.exploration is None:
            choices = tuple(int(head.argmax()) for head in heads)
        else:
            logs = [head.log_softmax(-1) for head in heads]
            choices = tuple(int(torch.multinomial(head.exp(), 1, generator=self.exploration)) for head in logs)
            log_prob = sum(float(head[index]) for head, index in zip(logs, choices))
            if self.trajectory is not None:
                self.trajectory.append(Decision(features, hidden.reshape(-1), choices, log_prob, float(value.item())))
        action = tactics(observation, reference, choices)
        self.features.record(action)
        if self.profile is not None:
            self.profile["inference_and_action"] += time.perf_counter() - start
        if self.audit:
            self.audit(heads, choices, action)
        return action


def balanced_batches(order, count):
    """Partition shuffled valid decisions into batches that differ by at most one."""
    return order.tensor_split(min(count, len(order)))


def lambda_returns(episode, gamma, gae_lambda):
    advantage, next_value = 0.0, 0.0
    advantages = []
    for step in reversed(episode):
        advantage = step.reward + gamma * next_value - step.value + gamma * gae_lambda * advantage
        advantages.append(advantage)
        next_value = step.value
    return advantages[::-1]


def optimize(policy, optimizer, episodes, *, audit=None, gamma=GAMMA, gae_lambda=GAE, entropy_weight=ENTROPY,
             retention=None, balance_feedforward=False, privileged=None):
    if privileged is not None and not balance_feedforward:
        raise ValueError("The separate league critic requires the feed-forward batch path")
    if balance_feedforward:
        from learning.action_study import FeedForward

        if not isinstance(policy, FeedForward):
            raise ValueError("Balanced decision shuffling requires a feed-forward policy")
        return optimize_feedforward(policy, optimizer, episodes, gamma=gamma, gae_lambda=gae_lambda,
                                    entropy_weight=entropy_weight, audit=audit, retention=retention,
                                    privileged=privileged)
    # Trajectories terminate at true duel endpoints. A chunk carries the hidden
    # state that preceded it and never crosses a reset.
    samples = []
    for episode_index, episode in enumerate(episodes):
        advantages = lambda_returns(episode, gamma, gae_lambda)
        for offset in range(0, len(episode), CHUNK):
            path = episode[offset:offset + CHUNK]
            samples.append((path, advantages[offset:offset + CHUNK], episode_index))
    shape = (len(samples), CHUNK)
    features = torch.zeros((*shape, policy.encoder[0].in_features))
    choices = torch.zeros((*shape, len(policy.heads)), dtype=torch.long)
    hidden = torch.stack([path[0].hidden for path, _, _ in samples])
    old_log_probs, advantages, returns = (torch.zeros(shape) for _ in range(3))
    mask = torch.zeros(shape, dtype=torch.bool)
    active = torch.ones((*shape, len(policy.heads)), dtype=torch.bool)
    for i, (path, gae, _) in enumerate(samples):
        n = len(path)
        mask[i, :n] = True
        features[i, :n] = torch.tensor([step.features for step in path])
        choices[i, :n] = torch.tensor([step.choices for step in path])
        if path[0].active_heads is not None:
            active[i, :n] = torch.tensor([step.active_heads for step in path])
        old_log_probs[i, :n] = torch.tensor([step.log_prob for step in path])
        advantages[i, :n] = torch.tensor(gae)
        returns[i, :n] = torch.tensor([a + step.value for a, step in zip(gae, path)])
    valid = advantages[mask]
    if audit is not None:
        audit["raw_advantage_mean"].append(valid.mean().item())
        audit["raw_advantage_sd"].append(valid.std(unbiased=False).item())
    advantages = (advantages - valid.mean()) / valid.std(unbiased=False).clamp_min(1e-6)
    if retention is not None:
        eligible, extra_loss = retention
        retain = torch.tensor([eligible[i] for _, _, i in samples])
    for _ in range(EPOCHS):
        for ids in torch.randperm(len(samples)).split(32):
            logits, values, _ = policy(features[ids], hidden[ids].unsqueeze(0))
            heads = [torch.distributions.Categorical(logits=head) for head in logits.split(policy.heads, dim=-1)]
            log_prob = sum(head.log_prob(choices[ids, :, i]) * active[ids, :, i] for i, head in enumerate(heads))
            entropy = sum(head.entropy() * active[ids, :, i] for i, head in enumerate(heads))
            ratio = (log_prob - old_log_probs[ids]).exp()
            adv = advantages[ids]
            clipped = ratio.clamp(1 - CLIP, 1 + CLIP) * adv
            surrogate = torch.minimum(ratio * adv, clipped)
            valid = mask[ids]
            loss = (-surrogate + .5 * (values - returns[ids]).square() - entropy_weight * entropy)[valid].mean()
            if retention is not None:
                use = valid & retain[ids, None]
                if use.any():
                    loss = loss + extra_loss(features[ids][use], logits[use])
            optimizer.zero_grad()
            loss.backward()
            norm = nn.utils.clip_grad_norm_(policy.parameters(), .5)
            if audit is not None:
                audit.setdefault("batch_decisions", []).append(valid.sum().item())
                audit["grad_norm"].append(norm.item())
                audit["actor_grad_norm"].append(policy.logits.weight.grad.norm().item())
                audit["ratio_outside_clip"].append(((ratio - 1).abs() > CLIP)[valid].float().mean().item())
                audit["surrogate_clipped"].append((ratio * adv > clipped)[valid].float().mean().item())
                audit["approx_kl"].append(((ratio - 1) - (log_prob - old_log_probs[ids]))[valid].mean().item())
                audit["entropy"].append(entropy[valid].mean().item())
                audit["value_loss"].append((values - returns[ids]).square()[valid].mean().item())
            optimizer.step()


def optimize_feedforward(policy, optimizer, episodes, *, gamma, gae_lambda, entropy_weight,
                         audit, retention, privileged):
    """Keep the legacy step count, balancing shuffled decisions instead of padded chunks."""
    from math import ceil

    steps = [d for episode in episodes for d in episode]
    x = torch.tensor([d.features for d in steps])
    choices = torch.tensor([d.choices for d in steps])
    old = torch.tensor([d.log_prob for d in steps])
    advantages = torch.tensor([a for episode in episodes for a in lambda_returns(episode, gamma, gae_lambda)])
    target = advantages + torch.tensor([d.value for d in steps])
    if audit is not None:
        audit["raw_advantage_mean"].append(advantages.mean().item())
        audit["raw_advantage_sd"].append(advantages.std(unbiased=False).item())
    advantages = (advantages - advantages.mean()) / advantages.std(unbiased=False).clamp_min(1e-6)
    if retention is not None:
        eligible, extra_loss = retention
        retain = torch.tensor([take for take, episode in zip(eligible, episodes, strict=True) for _ in episode])
    if privileged is not None:
        critic, critic_optimizer, sequences = privileged
        extra = torch.tensor([row for sequence in sequences for row in sequence])
    active = None if all(d.active_heads is None for d in steps) else torch.tensor(
        [d.active_heads if d.active_heads is not None else (True,) * len(policy.heads) for d in steps])
    count = ceil(sum(ceil(len(episode) / CHUNK) for episode in episodes) / 32)
    for _ in range(EPOCHS):
        for ids in balanced_batches(torch.randperm(len(steps)), count):
            logits, values, _ = policy(x[ids], None)
            heads = [torch.distributions.Categorical(logits=h) for h in logits.split(policy.heads, dim=-1)]
            log_prob = torch.stack([head.log_prob(choices[ids, i]) for i, head in enumerate(heads)], dim=-1)
            entropy = torch.stack([head.entropy() for head in heads], dim=-1)
            if active is not None:
                log_prob, entropy = log_prob * active[ids], entropy * active[ids]
            log_prob, entropy = log_prob.sum(-1), entropy.sum(-1)
            ratio = (log_prob - old[ids]).exp()
            adv = advantages[ids]
            clipped = ratio.clamp(1 - CLIP, 1 + CLIP) * adv
            surrogate = torch.minimum(ratio * adv, clipped)
            actor_loss = (-surrogate - entropy_weight * entropy).mean()
            if retention is not None:
                use = retain[ids]
                if use.any():
                    actor_loss = actor_loss + extra_loss(x[ids][use], logits[use])
            if privileged is not None:
                values = critic(x[ids], extra[ids])
            value_loss = (values - target[ids]).square().mean()
            optimizer.zero_grad()
            if privileged is not None:
                critic_optimizer.zero_grad()
                actor_loss.backward()
                (.5 * value_loss).backward()
                nn.utils.clip_grad_norm_(critic.parameters(), .5)
            else:
                (actor_loss + .5 * value_loss).backward()
            norm = nn.utils.clip_grad_norm_(policy.parameters(), .5)
            if audit is not None:
                audit.setdefault("batch_decisions", []).append(len(ids))
                audit["grad_norm"].append(norm.item())
                audit["actor_grad_norm"].append(policy.logits.weight.grad.norm().item())
                audit["ratio_outside_clip"].append(((ratio - 1).abs() > CLIP).float().mean().item())
                audit["surrogate_clipped"].append((ratio * adv > clipped).float().mean().item())
                audit["approx_kl"].append(((ratio - 1) - (log_prob - old[ids])).mean().item())
                audit["entropy"].append(entropy.mean().item())
                audit["value_loss"].append(value_loss.item())
            optimizer.step()
            if privileged is not None:
                critic_optimizer.step()


def evaluate(factory, opponent, seed_start, pairs, check_budget, *, high_latency=False, stock=False):
    options = dict(max_rtt_ms=150 if high_latency else 75,
                   targeting=TargetingYaw.HEAD if stock else TargetingYaw.BODY)
    return [[play(seed, flipped, opponent, factory, check_budget=check_budget, **options)
             for flipped in (False, True)] for seed in range(seed_start, seed_start + pairs)]


def summarize(matches, baseline=None):
    rows = [m for pair in matches for m in pair]
    mean = lambda key: statistics.mean(getattr(row, key) for row in rows)
    taps = sum(row.taps for row in rows)
    data = dict(matches=len(rows), wins=sum(row.score == 1 for row in rows),
                losses=sum(row.score == 0 for row in rows), timeouts=sum(row.timeout for row in rows),
                win_rate=sum(row.score == 1 for row in rows) / len(rows), score=mean("score"),
                dealt=mean("dealt"), received=mean("received"), ticks=mean("ticks"),
                targeting=sum(row.requests for row in rows) / taps if taps else None,
                accepted_per_tap=sum(row.hits for row in rows) / taps if taps else None,
                taps=taps, swings=sum(row.swings for row in rows), requests=sum(row.requests for row in rows),
                admitted=sum(row.admitted for row in rows), hits=sum(row.hits for row in rows),
                first_hit=sum(row.first_hit == 1 for row in rows) / len(rows),
                seat_scores=[statistics.mean(pair[seat].score for pair in matches) for seat in (0, 1)])
    if baseline is not None:
        deltas = [statistics.mean(a.score - b.score for a, b in zip(pair, ref)) for pair, ref in zip(matches, baseline)]
        wins = [statistics.mean(int(a.score == 1) - int(b.score == 1) for a, b in zip(pair, ref))
                for pair, ref in zip(matches, baseline)]
        rng = Random(1259)
        samples = sorted(statistics.mean(rng.choices(wins, k=len(wins))) for _ in range(2500))
        data.update(score_delta=statistics.mean(deltas), win_delta=statistics.mean(wins),
                    win_delta_ci=[samples[62], samples[2437]])
    return data


def train(seed, limit, validation_pairs, output, check_budget, log):
    torch.manual_seed(seed)
    policy = Policy()
    optimizer = torch.optim.Adam(policy.parameters(), lr=LR, eps=1e-5)
    torch.save(policy.state_dict(), output / f"{seed}-untrained.pt")
    factory = lambda s: Controller(policy, s)
    rng = Random(seed)
    exploration = torch.Generator().manual_seed(seed + 1_000_000)
    steps = decisions = 0
    start = time.monotonic()
    next_validation = min(CHECKPOINT_INTERVAL, limit - MAX_TICKS)
    validation = evaluate(factory, "Medium", VALIDATION, validation_pairs, check_budget)
    log(dict(stage="validation", seed=seed, steps=0, **summarize(validation)))
    episodes = []
    collected = 0
    while steps + MAX_TICKS <= limit:
        trajectory = []

        def reward(value):
            if trajectory:
                trajectory[-1].reward += value

        match = play(rng.randrange(1 << 52) + 100_000_000, bool(rng.getrandbits(1)), "Medium",
                     lambda s: Controller(policy, s, trajectory, exploration), on_reward=reward,
                     shaping=SHAPING * (1 - steps / limit), check_budget=check_budget)
        episodes.append(trajectory)
        steps += match.ticks
        decisions += len(trajectory)
        collected += len(trajectory)
        end = steps + MAX_TICKS > limit
        if collected >= ROLLOUT or end or steps >= next_validation:
            optimize(policy, optimizer, episodes)
            episodes.clear()
            collected = 0
        if steps >= next_validation or end:
            torch.save(policy.state_dict(), output / f"{seed}-{steps}.pt")
            validation = evaluate(factory, "Medium", VALIDATION, validation_pairs, check_budget)
            log(dict(stage="validation", seed=seed, steps=steps, decisions=decisions,
                     elapsed_seconds=round(time.monotonic() - start, 2), **summarize(validation)))
            next_validation += CHECKPOINT_INTERVAL
    return steps


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="fresh directory under ignored out/ or checkpoints/")
    parser.add_argument("--smoke", action="store_true", help="only one 4,000-tick pipeline and replay check")
    args = parser.parse_args()
    if not args.output.resolve().is_relative_to(Path("out").resolve()) and not args.output.resolve().is_relative_to(
            Path("checkpoints").resolve()):
        parser.error("output must be inside out/ or checkpoints/")
    output = args.output
    output.mkdir(parents=False)
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    suite = (("Medium", 2, False, False),) if args.smoke else (
        ("Medium", 40, False, False), ("Hard", 24, False, False), ("Max", 24, False, False),
        ("Medium", 16, True, False), ("Medium", 16, False, True),
    )
    seeds, limit, validation_pairs = ((TRAIN_SEEDS[0],), 4_000, 2) if args.smoke else (TRAIN_SEEDS, 120_000, 12)
    timeout = 90 if args.smoke else 600
    manifest = dict(commit=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
                    python=platform.python_version(), torch=str(torch.__version__), platform=platform.platform(),
                    observation_schema=SCHEMA, features=FEATURES, width=WIDTH, heads=HEADS,
                    training_seeds=seeds, per_seed_tick_cap=limit, hard_wall_seconds=timeout,
                    validation_start=VALIDATION, validation_pairs=validation_pairs,
                    held_out_start=HELD_OUT, held_out_suite=suite, training_rtt_cap_ms=75, targeting="body",
                    rollout=ROLLOUT, epochs=EPOCHS, chunk=CHUNK, gamma=GAMMA, gae=GAE, clip=CLIP,
                    entropy=ENTROPY, learning_rate=LR, max_ticks=MAX_TICKS, initial_shaping=SHAPING,
                    source_sha256={p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                                   for p in (Path(__file__), Path(__file__).with_name("pilot_env.py"))})
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    start = time.monotonic()

    def check_budget():
        if time.monotonic() - start > timeout:
            raise SystemExit("Pilot wall-clock cap reached. Completed checkpoints and logs were preserved.")

    def log(row):
        line = json.dumps(row, sort_keys=True)
        print(line, flush=True)
        with (output / "progress.jsonl").open("a") as stream:
            stream.write(line + "\n")

    endpoints = [(seed, train(seed, limit, validation_pairs, output, check_budget, log)) for seed in seeds]
    policy = Policy()
    policy.load_state_dict(torch.load(output / f"{seeds[0]}-untrained.pt", weights_only=True))
    frozen = lambda s: Controller(policy, s)
    for i, (level, pairs, high_latency, stock) in enumerate(suite):
        start_seed = HELD_OUT + i * 1000
        options = dict(high_latency=high_latency, stock=stock)
        tag = dict(opponent=level, high_latency=high_latency, stock=stock, seed_start=start_seed)
        reference = evaluate(lambda s: ScriptedOpponent("Medium", seed=s),
                             level, start_seed, pairs, check_budget, **options)
        policy.load_state_dict(torch.load(output / f"{seeds[0]}-untrained.pt", weights_only=True))
        initial = evaluate(frozen, level, start_seed, pairs, check_budget, **options)
        if reference != initial:
            raise ValueError("untrained greedy policy departed from its documented scripted prior")
        raw = {label: [[asdict(m) for m in pair] for pair in matches]
               for label, matches in (("scripted", reference), ("untrained", initial))}
        log(dict(stage="scripted", **tag, **summarize(reference)))
        log(dict(stage="untrained", **tag, **summarize(initial)))
        for seed, steps in endpoints:
            policy.load_state_dict(torch.load(output / f"{seed}-{steps}.pt", weights_only=True))
            matches = evaluate(frozen, level, start_seed, pairs, check_budget, **options)
            if i == 0:
                replay = evaluate(frozen, level, start_seed, 1, check_budget, **options)
                if matches[0] != replay[0]:
                    raise ValueError("checkpoint replay changed on an identical paired seed")
            raw[str(seed)] = [[asdict(m) for m in pair] for pair in matches]
            log(dict(stage="held_out", seed=seed, steps=steps, **tag, **summarize(matches, initial)))
        (output / f"held-out-{i}.json").write_text(json.dumps(raw) + "\n")
    log(dict(stage="complete", seconds=round(time.monotonic() - start, 2), training_steps=sum(n for _, n in endpoints)))


if __name__ == "__main__":
    main()
