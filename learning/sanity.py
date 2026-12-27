"""Small, seeded curriculum that exercises the existing Minecraft scheduler and PPO."""

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
import json
from math import atan2, cos, degrees, hypot, radians, sin
from pathlib import Path
from random import Random
from statistics import mean
from time import monotonic, perf_counter

import torch

from learning.pilot import Decision, Policy, WIDTH, optimize
from learning.pilot_audit import update_trace
from physics._math import float32
from physics.damage import PlayerDamageState, Weapon
from physics.duel import Duel, DuelAction, DuelConfig, PlayerSetup, TargetingYaw
from physics.geometry import player_bounds
from physics.movement import ClientMovement, MovementInput
from physics.scheduler import DuelScheduler
from physics.scripted import ScriptedOpponent
from physics.targeting import ClientTarget, ClientView, PickKind, pick_player

MOUSE = (-100, -24, 0, 24, 100)
INPUTS = 12


@dataclass(frozen=True)
class Task:
    name: str
    heads: tuple[int, ...]
    horizon: int
    ticks: int
    pass_rate: float
    minimum_gain: float


TASKS = (
    Task("timing", (2,), 19, 24_000, .90, .45),
    Task("stationary_aim", (5, 2), 26, 45_000, .85, .40),
    Task("moving_aim", (5, 2), 30, 55_000, .75, .35),
    Task("distance", (3,), 38, 55_000, .75, .45),
    Task("passive_duel", (5, 3, 2), 100, 95_000, .75, .40),
    Task("easy_duel", (5, 3, 2), 100, 145_000, .55, .40),
)
DEVELOPMENT, HELD_OUT = 83_000_000, 84_000_000
NEUTRAL = DuelAction()


def geometry(observation):
    a, b = observation.own, observation.opponent
    dx, _, dz = (y - x for x, y in zip(a.movement.position, b.feet))
    yaw = radians(a.yaw)
    sine, cosine = sin(yaw), cos(yaw)
    lateral, ahead = dx * cosine + dz * sine, dz * cosine - dx * sine
    vx, _, vz = a.movement.velocity
    return hypot(dx, dz), degrees(atan2(-lateral, ahead)), vx * cosine + vz * sine, vz * cosine - vx * sine


def features(observation, old_distance, last_tap):
    distance, angle, lateral, forward = geometry(observation)
    a, b = observation.own, observation.opponent
    return (
        (distance - 2.6) / 2, angle / 90, sin(radians(angle)), cos(radians(angle)),
        lateral * 4, forward * 4, (distance - old_distance) * 4,
        b.hurt_time / 10, a.hurt_time / 10, a.health / 20, float(a.movement.on_ground), float(last_tap),
    )


def action(task, observation, choices):
    own = observation.own
    if task.name == "timing":
        return DuelAction(attack_presses=choices[0])
    if task.name == "distance":
        return DuelAction(movement=MovementInput(back=choices[0] == 0, forward=choices[0] == 2))
    turn = float32(own.yaw + MOUSE[choices[0]] * .15)
    move = choices[1] if len(choices) == 3 else 1
    return DuelAction(yaw=turn, movement=MovementInput(back=move == 0, forward=move == 2),
                      attack_presses=choices[-1])


def scripted(task, observation):
    distance, angle, _, speed = geometry(observation)
    remote = observation.opponent
    if task.name == "timing":
        return (int(remote.hurt_time == 0),)
    own = observation.own
    travel = 2 if distance - 2.6 > .11 + max(0, 1.5 * speed) else (
        0 if 2.6 - distance > .11 + max(0, -1.5 * speed) else 1)
    if task.name == "distance":
        return (travel,)
    turn = min(range(len(MOUSE)), key=lambda index: abs(angle - MOUSE[index] * .15))
    yaw = float32(own.yaw + MOUSE[turn] * .15)
    view = ClientView(own.movement.position, yaw, own.pitch)
    hit = pick_player(view, ClientTarget(1, player_bounds(remote.feet)), floor_height=4).kind is PickKind.ENTITY
    press = int(hit and remote.hurt_time <= 1)
    if len(task.heads) == 2:
        return turn, press
    return turn, 2 if distance > 2.48 else 0 if distance < 1.62 else 1, press


def initial_world(task, seed):
    rng = Random(seed)
    mode = task.name
    distance = rng.uniform(1.05, 5.65) if mode == "distance" else rng.uniform(1.85, 2.35)
    aim = 0.0
    if "aim" in mode:
        aim = rng.choice((-1, 1)) * rng.uniform(20, 100)
    if "duel" in mode:
        distance, aim = rng.uniform(3.15, 4.6), rng.uniform(-45, 45)
    resistance = rng.randint(14, 20) if mode == "timing" else 0
    target = PlayerDamageState(hurt_resistant_time=resistance, hurt_time=max(0, resistance - 10),
                               last_damage=8 if resistance else 0)
    first = PlayerSetup(ClientMovement((0, 4, 0), (0, -.0784, 0), True), weapon=Weapon.DIAMOND_SWORD, yaw=aim)
    second = PlayerSetup(ClientMovement((0, 4, distance), (0, -.0784, 0), True), target,
                         Weapon.DIAMOND_SWORD, 180)
    duel = Duel(first, second, seed=seed, config=DuelConfig(max_ticks=task.horizon, targeting_yaw=TargetingYaw.BODY))
    return DuelScheduler(duel), rng.choice((-1, 1))


@dataclass
class Result:
    success: bool
    hit: bool
    win: bool
    loss: bool
    ticks: int
    taps: int
    requests: int
    dealt: float
    received: float
    settled: int


def episode(task, seed, choose, deadline, profile):
    if monotonic() > deadline:
        raise SystemExit("diagnostic training wall-clock cap reached")
    scheduler, direction = initial_world(task, seed)
    observe = scheduler.observe

    def measured_view(player):
        start = perf_counter()
        result = observe(player)
        profile["observation"] += perf_counter() - start
        return result

    scheduler.observe = measured_view
    mode = task.name
    bot = ScriptedOpponent("Easy", seed=seed + 7_000) if mode == "easy_duel" else None
    trajectory = []
    own_state = scheduler.observe(0)
    distance, angle, _, _ = geometry(own_state)
    old_distance = distance
    old_angle = abs(angle)
    tap = 0
    taps = requests = 0
    received = dealt = 0.0
    settled = 0
    reward_parts = Counter()

    def act(player, tick, observation):
        nonlocal tap, taps, old_distance, direction
        if player:
            if bot:
                return bot.act(observation)
            if mode == "moving_aim":
                x = observation.own.movement.position[0]
                if abs(x) > .9 and x * direction > 0:
                    direction = -direction
                return DuelAction(movement=MovementInput(right=direction > 0, left=direction < 0))
            return NEUTRAL
        start = perf_counter()
        state = features(observation, old_distance, tap)
        old_distance = state[0] * 2 + 2.6
        profile["features"] += perf_counter() - start
        start = perf_counter()
        choices, record = choose(observation, state)
        control = action(task, observation, choices)
        tap = control.attack_presses
        taps += tap
        if record is not None:
            trajectory.append(record)
        profile["inference_and_action"] += perf_counter() - start
        return control

    for tick in range(1, task.horizon + 1):
        start = perf_counter()
        prior = sum(profile[k] for k in ("observation", "features", "inference_and_action"))
        frame = scheduler.step_observed(act)
        profile["simulator"] += perf_counter() - start - (
            sum(profile[k] for k in ("observation", "features", "inference_and_action")) - prior)
        a, b = scheduler.duel.server
        damage, taken = 20 - b.damage.health, 20 - a.damage.health
        requests += sum(event.intent.attacker == 0 for event in frame.server.attacks)
        distance, angle, _, speed = geometry(scheduler.observe(0))
        angle = abs(angle)
        hit = damage > 0
        if mode == "distance" and tick > task.horizon - 10:
            settled += abs(distance - 2.6) <= .25 and abs(speed) <= .11
        first_hit = mode in ("timing", "stationary_aim", "moving_aim") and hit
        finish = first_hit or frame.server.outcome is not None
        reward_parts["tap_cost"] -= (.15 if mode == "timing" else .035) * tap
        dense = 0.0
        if "aim" in mode or "duel" in mode:
            dense += .012 * (old_angle - angle) / 15
        if mode == "distance" or "duel" in mode:
            goal = abs(distance - (2.6 if mode == "distance" else 2.3))
            dense += .08 - .12 * min(goal, 2) if mode == "distance" else -.010 * min(goal, 2)
        terminal = 0.0
        win = b.damage.dead
        loss = a.damage.dead
        if first_hit:
            terminal = 1 - .018 * tick
        elif mode == "distance" and finish:
            terminal = float(settled >= 7)
        elif "duel" in mode and finish:
            terminal = float(win) - float(loss) - .1 * (not win and not loss)
        damage_reward = 0.0 if "duel" not in mode else .085 * ((damage - dealt) - (taken - received))
        reward_parts["dense"] += dense
        reward_parts["terminal"] += terminal
        reward_parts["damage"] += damage_reward
        if trajectory:
            trajectory[-1].reward += terminal + damage_reward + dense - (.15 if mode == "timing" else .035) * tap
        old_angle, dealt, received = angle, damage, taken
        if finish:
            break
    if mode == "timing":
        success = hit and taps == 1
    elif "aim" in mode:
        success = hit and taps <= 3
    elif mode == "distance":
        success = settled >= 7
    else:
        success = win
    return Result(success, hit, win, loss, tick, taps, requests, dealt, received, settled), trajectory, reward_parts


def chooser(policy, mode, generator):
    hidden = torch.zeros(1, 1, WIDTH)

    @torch.no_grad()
    def choose(_, state):
        nonlocal hidden
        prior = hidden
        logits, value, hidden = policy(torch.tensor([[state]], dtype=torch.float32), prior)
        heads = logits.flatten().split(policy.heads)
        if mode == "greedy":
            return tuple(int(head.argmax()) for head in heads), None
        logs = [head.log_softmax(0) for head in heads]
        decisions = tuple(int(torch.multinomial(head.exp(), 1, generator=generator)) for head in logs)
        if mode == "sampled":
            return decisions, None
        return decisions, Decision(state, prior.flatten(), decisions,
                                    sum(float(head[i]) for head, i in zip(logs, decisions)), value.item())

    return choose


def evaluate(task, policy, mode, start_seed, episodes, deadline):
    start = perf_counter()
    rows = []
    for seed in range(start_seed, start_seed + episodes):
        if mode == "random":
            rng = Random(seed - 23)
            choose = lambda obs, state: (tuple(rng.randrange(n) for n in task.heads), None)
        elif mode == "scripted":
            choose = lambda obs, state: (scripted(task, obs), None)
        else:
            choose = chooser(policy, mode, torch.Generator().manual_seed(seed - 23))
        result, _, _ = episode(task, seed, choose, deadline, defaultdict(float))
        rows.append(asdict(result))
    report = {key: mean(row[key] for row in rows) for key in rows[0]}
    report["targeting"] = sum(row["requests"] for row in rows) / max(1, sum(row["taps"] for row in rows))
    return report, rows, perf_counter() - start


def run(out, emit):
    # Includes the pilot-update reproduction and all sanity training, with
    # evaluation conservatively counted against the same wall-clock cap.
    deadline = monotonic() + 570
    update_trace(emit)
    transferred = None
    for index, task in enumerate(TASKS):
        torch.manual_seed(623 + index)
        policy = Policy(INPUTS, task.heads, scripted_prior=False)
        if task.name == "easy_duel":
            policy.load_state_dict(transferred)
        optimizer = torch.optim.Adam(policy.parameters(), lr=7e-4, eps=1e-5)
        rng = Random(3_225 + index)
        generator = torch.Generator().manual_seed(882 + index)
        offset = index * 1000
        seed = HELD_OUT + offset
        development = DEVELOPMENT + offset
        emit(dict(stage="criteria", task=asdict(task), held_out_start=seed, held_out_count=96,
                  development_start=development, initialized_from="passive_duel" if task.name == "easy_duel" else "random"))
        raw = {}
        baseline = {}
        timing = defaultdict(float)
        for mode in ("random", "scripted", "greedy", "sampled"):
            summary, raw[mode], elapsed = evaluate(task, policy, mode, seed, 96, deadline)
            timing["evaluation"] += elapsed
            baseline[mode] = summary
            emit(dict(stage="baseline", task=task.name, mode=mode, **summary))
        ticks = decisions = 0
        last = perf_counter()
        while ticks + task.horizon <= task.ticks:
            paths = []
            samples = 0
            optimizer_stats = defaultdict(list)
            while samples < 1024 and ticks + task.horizon <= task.ticks:
                episode_seed = rng.randrange(100_000_000, 1 << 45)
                result, path, parts = episode(task, episode_seed, chooser(policy, "train", generator), deadline, timing)
                ticks += result.ticks
                decisions += len(path)
                samples += len(path)
                paths.append(path)
            start = perf_counter()
            optimize(policy, optimizer, paths, audit=optimizer_stats)
            timing["ppo"] += perf_counter() - start
            if ticks >= 5_000 and ((ticks // 5000) != ((ticks - samples) // 5000) or ticks + task.horizon > task.ticks):
                summary, _, elapsed = evaluate(task, policy, "greedy", development, 32, deadline)
                timing["evaluation"] += elapsed
                emit(dict(stage="development", task=task.name, training_ticks=ticks, **summary,
                          gradient=mean(optimizer_stats["grad_norm"]), entropy=mean(optimizer_stats["entropy"])))
                if summary["success"] >= min(1.0, task.pass_rate + .07) and summary["success"] >= (
                        baseline["random"]["success"] + task.minimum_gain):
                    break
        for mode in ("greedy", "sampled"):
            summary, raw["trained_" + mode], elapsed = evaluate(task, policy, mode, seed, 96, deadline)
            timing["evaluation"] += elapsed
            passed = summary["success"] >= task.pass_rate and summary["success"] - baseline["random"]["success"] >= task.minimum_gain
            emit(dict(stage="test", task=task.name, mode=mode, training_ticks=ticks, decisions=decisions,
                      passed=passed, **summary))
        emit(dict(stage="profile", task=task.name, ticks=ticks, seconds=dict(timing),
                  training_wall=perf_counter() - last, decisions=decisions))
        (out / f"{task.name}.json").write_text(json.dumps(raw) + "\n")
        torch.save(policy.state_dict(), out / f"{task.name}.pt")
        if task.name == "passive_duel":
            transferred = policy.state_dict()
        if task.name == "timing" and max(mean(m["success"] for m in raw[key])
                                         for key in ("trained_greedy", "trained_sampled")) < .70:
            emit(dict(stage="early_stop", reason="No reliable improvement on the isolated timing gate"))
            break


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir()
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)

    def emit(row):
        line = json.dumps(row)
        print(line, flush=True)
        with (args.output / "progress.jsonl").open("a") as stream:
            stream.write(line + "\n")

    run(args.output, emit)
