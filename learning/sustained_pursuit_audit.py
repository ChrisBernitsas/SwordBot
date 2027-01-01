"""Measure reach recovery against non-reentering opponents on fresh pursuit seeds."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from itertools import product
import json
from multiprocessing import get_context
from pathlib import Path
from random import Random

import torch

from learning.curriculum_env import bearing, controls
from learning.nextgen_rollout import DecisionClient, sample_actions
from learning.pursuit_probe import pursuit_choice
from learning.pursuit_task import STYLES, PursuitMatch
from learning.sustained_reentry_forks import initialize
from physics.fixed_rule import has_pick

BASE = 974_921_000


@torch.no_grad()
def play(task):
    from learning.sustained_reentry_forks import ACTORS

    label, mode, job = task
    match = PursuitMatch(job, short=False, client_feedback=True)
    bot = None if label == "direct" else DecisionClient(ACTORS[label], Random(job[0]).getrandbits(48), match.scheduler.duel._world)

    def action(player, tick, obs):
        if player != match.player:
            return match.rival(obs)
        if bot is None:
            move = controls(obs, pursuit_choice(obs))
        else:
            feedback = match.scheduler.feedback(player)
            values = bot.encode(obs, feedback)
            choices, _ = sample_actions(bot.actor, torch.tensor([values]), [bot], mode == "sampled")
            move = bot.action(obs, tuple(choices[0].tolist()))
        _, _, _, gap, yaw, pitch = bearing(obs)
        yaw = (yaw - (move.yaw - obs.own.yaw) + 180) % 360 - 180
        pitch -= move.pitch - obs.own.pitch
        match.decisions += 1
        match.aim_count = match.aim_count + 1 if abs(yaw) <= 15 and abs(pitch) <= 8 else 0
        if match.aim_count == 3 and match.first_aim is None:
            match.first_aim = match.decisions
        match.taps += move.attack_presses
        match.out_taps += move.attack_presses if gap > 3.6 else 0
        if match.first_reach is None and has_pick(obs, move.yaw, move.pitch):
            match.first_reach = tick + 1
        return move

    takeoffs = 0
    while not match.outcome:
        frame = match.scheduler.step_observed(action)
        takeoffs += sum(c.player == match.player and c.state.movement.jump_ticks == 10 and
                        c.state.movement.sprinting for c in frame.clients)
        match.finish_tick(frame, False)
    return dict(label=label, mode=mode, sprint_takeoffs=takeoffs, **match.result())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text())
    models = {k: v["path"] for k,v in manifest.items()}
    jobs = [(BASE+i, side, style, (45, 75)[i%2], (75, 150)[i%5 == 4])
            for i, side, style in product(range(8), (0, 1), (*STYLES, "sprint"))]
    tasks = [(label, mode, job) for label, mode in (
        ("direct", "scripted"), *product(models, ("sampled", "greedy"))) for job in jobs]
    with args.output.open("x") as target, ProcessPoolExecutor(
            args.workers, mp_context=get_context("spawn"), initializer=initialize,
            initargs=(models,)) as pool:
        for row in pool.map(play, tasks, chunksize=6):
            print(json.dumps(row), file=target)


if __name__ == "__main__":
    main()
