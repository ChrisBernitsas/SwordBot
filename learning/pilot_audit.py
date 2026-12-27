"""Inspect saved pilot checkpoints and reproduce one short update trace."""

from collections import Counter, defaultdict
from itertools import product
import json
from pathlib import Path
from random import Random
from statistics import mean
from time import perf_counter

import torch

from learning.pilot import Controller, HEADS, LR, Policy, ROLLOUT, SHAPING, TRAIN_SEEDS, optimize, summarize
from learning.pilot_env import play, tactics
from physics.scripted import ScriptedOpponent
from physics.geometry import player_bounds
from physics.targeting import ClientTarget, ClientView, PickKind, pick_player


class ActionStats:
    def __init__(self):
        self.count = 0
        self.probs = torch.zeros(sum(HEADS))
        self.greedy = [Counter() for _ in HEADS]
        self.chosen = [Counter() for _ in HEADS]
        self.executed = Counter()
        self.entropy = 0.0

    def __call__(self, heads, choices, action):
        self.count += 1
        logs = [head.log_softmax(0) for head in heads]
        probs = [log.exp() for log in logs]
        self.probs += torch.cat(probs)
        self.entropy += sum(float(-(p * log).sum()) for p, log in zip(probs, logs))
        for i, (head, choice) in enumerate(zip(heads, choices)):
            self.greedy[i][int(head.argmax())] += 1
            self.chosen[i][choice] += 1
        move = action.movement
        self.executed.update(tap=action.attack_presses, forward=int(move.forward), back=int(move.back),
                             jump=int(move.jump), left=int(move.left), right=int(move.right), sprint=int(move.sprint))

    def report(self):
        return dict(decisions=self.count, probs=[(head / self.count).tolist() for head in self.probs.split(HEADS)],
                    greedy=self.greedy, chosen=self.chosen,
                    executed={k: v / self.count for k, v in self.executed.items()}, entropy=self.entropy / self.count)


def compare_saved(root, emit):
    for seed in TRAIN_SEEDS:
        latest = max(root.glob(f"{seed}-[0-9]*.pt"), key=lambda p: int(p.stem.split("-")[-1]))
        initial = torch.load(root / f"{seed}-untrained.pt", weights_only=True)
        for label, weights in (("initial", initial), ("trained", torch.load(latest, weights_only=True))):
            policy = Policy()
            policy.load_state_dict(weights)
            delta = {name: (weights[name] - initial[name]).norm().item() for name in weights}
            for mode in ("greedy", "sampled", "common"):
                audit = ActionStats()
                draws = 24 if mode != "common" else 6

                def factory(aim_seed):
                    rng = torch.Generator().manual_seed(aim_seed + 1091) if mode == "sampled" else None
                    controller = Controller(policy, aim_seed, exploration=rng, audit=audit)
                    if mode != "common":
                        return controller

                    class ReferencePath:
                        def __init__(self):
                            self.reference = ScriptedOpponent("Medium", seed=aim_seed)

                        def act(self, observation):
                            controller.act(observation)
                            return self.reference.act(observation)

                    return ReferencePath()

                matches = [[play(64_000_000 + i, flip, "Medium", factory) for flip in (False, True)]
                           for i in range(draws)]
                emit(dict(stage="checkpoint", seed=seed, weights=label, mode=mode, delta=delta,
                          actions=audit.report(), **summarize(matches)))


class Variant:
    """Pick only from the same residual actions used by the pilot."""

    def __init__(self, seed, options):
        self.reference = ScriptedOpponent("Medium", seed=seed)
        self.press, self.travel, self.jump = options

    def act(self, observation):
        ref = self.reference.act(observation)
        attack = 0
        if self.press:
            aim = ClientView(observation.own.movement.position, ref.yaw, ref.pitch)
            remote = ClientTarget(1, player_bounds(observation.opponent.feet))
            picked = pick_player(aim, remote, floor_height=4).kind is PickKind.ENTITY
            attack = 1 if picked and (self.press == 1 or observation.opponent.hurt_time <= 1) else 2
        return tactics(observation, ref, (attack, self.travel, self.jump))


def expressivity(emit):
    def evaluate(options, seed_start, pairs):
        return [[play(seed_start + i, flip, "Medium", lambda s: Variant(s, options)) for flip in (False, True)]
                for i in range(pairs)]

    # Select using calibration seeds only. Held-out threshold: >=10 points and
    # a paired 95% interval above zero against the all-default controller.
    options = list(product((0, 1, 2), (0, 1), (0, 1)))
    ranked = [(summarize(evaluate(variant, 65_000_000, 12))["score"], variant) for variant in options]
    score, best = max(ranked)
    baseline = evaluate((0, 0, 0), 66_000_000, 40)
    emit(dict(stage="expressivity", best=best, calibration_score=score, calibration=sorted(ranked),
              baseline=summarize(baseline), held_out=summarize(evaluate(best, 66_000_000, 40), baseline)))


def update_trace(emit, *, checkpoint=None, seed=TRAIN_SEEDS[0]):
    torch.manual_seed(seed)
    policy = Policy()
    if checkpoint is not None:
        policy.load_state_dict(torch.load(checkpoint, weights_only=True))
    opt = torch.optim.Adam(policy.parameters(), lr=LR, eps=1e-5)
    generator = torch.Generator().manual_seed(seed + 1_000_000)
    rng = Random(seed)
    steps = 0
    for update in range(4 if checkpoint is None else 1):
        episodes, decisions = [], 0
        rewards = [0.0, 0.0, 0.0]
        dealt = received = 0.0
        audit, profile = defaultdict(list), defaultdict(float)
        old = [x.detach().clone() for x in policy.parameters()]
        stats = ActionStats()
        start = perf_counter()
        while decisions < ROLLOUT:
            trajectory = []

            def reward(value):
                if trajectory:
                    trajectory[-1].reward += value

            def components(terminal, dealt, received):
                for i, value in enumerate((terminal, dealt, received)):
                    rewards[i] += value

            result = play(rng.randrange(1 << 52) + 100_000_000, bool(rng.getrandbits(1)), "Medium",
                          lambda s: Controller(policy, s, trajectory, generator, audit=stats, profile=profile),
                          on_reward=reward, shaping=0.0 if checkpoint else SHAPING * (1 - steps / 120_000),
                          reward_components=components)
            dealt += result.dealt
            received += result.received
            steps += result.ticks
            decisions += len(trajectory)
            episodes.append(trajectory)
        collection = perf_counter() - start
        start = perf_counter()
        optimize(policy, opt, episodes, audit=audit)
        profile["ppo"] = perf_counter() - start
        delta = sum((p.detach() - initial).square().sum().item() for p, initial in zip(policy.parameters(), old)) ** .5
        emit(dict(stage="update_reproduction", update=update + 1, server_ticks=steps,
                  seed=seed, checkpoint=None if checkpoint is None else checkpoint.name,
                  collection_seconds=collection, profile=dict(profile), rewards=rewards, episodes=len(episodes),
                  dealt=dealt / len(episodes), received=received / len(episodes),
                  delta_l2=delta, actions=stats.report(),
                  optimizer={k: dict(mean=mean(v), minimum=min(v), maximum=max(v)) for k, v in audit.items()}))


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("out/rl-pilot"))
    parser.add_argument("--updates", action="store_true")
    parser.add_argument("--late-updates", action="store_true")
    args = parser.parse_args()
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    def emit(row):
        print(json.dumps(row), flush=True)
    if args.late_updates:
        for seed in TRAIN_SEEDS:
            checkpoint = max(args.root.glob(f"{seed}-[0-9]*.pt"), key=lambda p: int(p.stem.split("-")[-1]))
            update_trace(emit, checkpoint=checkpoint, seed=seed)
    elif args.updates:
        update_trace(emit)
    else:
        compare_saved(args.root, emit)
        expressivity(emit)
