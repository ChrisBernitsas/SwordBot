"""Bounded offline terminal-reward schema pilot. Never accesses the promotion bank."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from multiprocessing import get_context
from pathlib import Path
from random import Random
from statistics import mean
from time import monotonic

import torch

from learning.bedwars_evolving_league import checkpoint_catalog
from learning.bedwars_league_equipment import verified_snapshot
from learning.bedwars_mixed import ARMOR_CROSS, MixedJob, RTT_RANGES
from learning.bedwars_rollout import load_snapshot
from learning.bedwars_train import FEATURES, LR
from learning.league_sequence_ppo import update
from learning.nextgen_rollout import Actor, Critic, Game, SPEC, play_cohort

SEEDS = (122119, 122309)
MAX_PER_FIGHT = 300
ARMS = ("B", "C", "D")
LEARNED = ("B-73907", "FrozenV3", "FrozenV4", "FrozenApproach")
OPPONENTS = (
    ("Easy", "Medium", "Hard", "Reset", "Critical", "BlockTrade", "Spacing"),
    LEARNED,
    ("HumanReentry", "P4", "FourRule"),
    ("Max", "Fixed"),
)
EVAL = ("Easy", "Max", "Fixed", "HumanReentry", "P4", "FourRule", "FrozenV4", "FrozenApproach",
        "AirReentry", "PatientBlock", "WideCounter", "HeldoutRetreat")
MONITOR = ("Easy", "Fixed", "HumanReentry", "AirReentry", "HeldoutRetreat", "B-73907")


def job_stream(seed, arm):
    rng = Random(seed)
    ordinal = 0
    while True:
        stream = rng.getrandbits(52) + (1 << 61)
        role = ordinal % 2
        ordinal += 1
        category = rng.choices(range(len(OPPONENTS)), (40, 25, 15, 20))[0]
        rival = rng.choice(OPPONENTS[category])
        band = "close" if category == 3 else rng.choices(("close", "approach", "long"), (30, 50, 20))[0]
        common = MixedJob(stream, role, rival, "rehearsal" if category == 3 else "mixed", band,
                          rng.choice(ARMOR_CROSS), rng.choice(RTT_RANGES), rng.choice((20, 55, 100)))
        # Precompute a separate curriculum stream without disturbing matched B/C geometry.
        yield common, Random(stream ^ 0xAB910) if arm == "D" else None


def stage_job(job, rng, fraction):
    if rng is None:
        return job
    if fraction < .23:
        easy_share, choices, weights = .95, ("Passive", "Limited", "Easy"), (72, 23, 5)
    elif fraction < .48:
        easy_share, choices, weights = .85, ("Passive", "Limited", "Retaliation", "Easy"), (35, 25, 25, 15)
    elif fraction < .73:
        easy_share, choices, weights = .70, ("Passive", "Limited", "Retaliation", "Easy", "Medium"), (15, 15, 30, 30, 10)
    else:
        easy_share, choices, weights = .55, ("Passive", "Limited", "Retaliation", "Easy", "Medium"), (10, 8, 22, 40, 20)
    if rng.random() >= easy_share:
        return job
    rival = rng.choices(choices, weights)[0]
    if rival in ("Passive", "Limited"):
        return replace(job, rival=rival, stratum="foundation", band="close", yaw=15 if fraction < .23 else 35,
                       tick_limit=160)
    return replace(job, rival=rival, stratum="curriculum", band=rng.choice(("close", "close", "approach")))


def evaluation_jobs(opponents, start, replicas):
    for i, rival in enumerate(opponents):
        for j in range(replicas):
            idx = i * replicas + j
            band = ("close", "approach", "long", "approach")[(i+j) % 4]
            kit = ARMOR_CROSS[(i+3*j) % 4]
            rtt = RTT_RANGES[(2*i+j) % 4]
            for side in (0, 1):
                yield MixedJob(start + idx, side, rival, "probe", band, kit, rtt, (20, 55, 95)[idx % 3])


def direct_jobs(start, pairs=12):
    return tuple(replace(j, rival="candidate") for j in evaluation_jobs(("candidate",), start, pairs))


def references():
    catalog = checkpoint_catalog()
    return {name: verified_snapshot(*catalog[name][:4]) for name in LEARNED}


def initialize(snapshots):
    torch.set_num_threads(1)
    global FROZEN, BASE, ACTORS
    BASE = snapshots["B-73907"]
    FROZEN = {n: load_snapshot(d) for n, d in snapshots.items()}
    ACTORS = {}


def state_bytes(state):
    data = BytesIO()
    torch.save(state, data)
    return data.getvalue()


def make_worker_actor(arm, state):
    if arm not in ACTORS:
        ACTORS[arm] = Actor(arm, BASE)
    actor = ACTORS[arm]
    if state is not None:
        actor.load_state_dict(torch.load(BytesIO(state), map_location="cpu", weights_only=True))
    return actor.eval()


def worker(task):
    arm, params, jobs, sampled, training, rival, swap_roles = task
    actor = make_worker_actor(arm, params)
    # The opponent may share the same architecture label as the learner.
    other = None
    if rival is not None:
        other = Actor(rival[0], BASE)
        if rival[1] is not None:
            other.load_state_dict(torch.load(BytesIO(rival[1]), map_location="cpu", weights_only=True))
        other.eval()
    return play_cohort([Game(j, actor, FROZEN, other=other, sampled=sampled, training=training,
                             measure=not training, swap_roles=swap_roles) for j in jobs])


def collect(pool, arm, state, jobs, *, sampled=True, training=False, rival=None, width=6, swap_roles=False):
    batch = tuple(jobs)
    args = [(arm, state, batch[i:i+width], sampled, training, rival, swap_roles) for i in range(0, len(batch), width)]
    return [row for cohort in pool.map(worker, args) for row in cohort]


def metrics(rows):
    return dict(n=len(rows), win=mean(x["win"] for x in rows), timeouts=mean(x["timeouts"] for x in rows),
                score=mean(x["win"] + .5*x["timeouts"] for x in rows),
                ticks=mean(x["ticks"] for x in rows))


def checkpoint(path, arm, seed, tick, actor, critic, optimizer, critic_opt):
    # Unique output directory and filenames preserve all earlier model artifacts.
    torch.save(dict(schema="flat-bedwars-v1" if arm == "B" else SPEC.manifest(),
                    arm=arm, seed=seed, ticks=tick, actor=actor.state_dict(), critic=critic.state_dict(),
                    optimizer=optimizer.state_dict(), critic_optimizer=critic_opt.state_dict()), path)


class Training:
    def __init__(self, arm, seed, snapshot, saved_critic, folder):
        torch.manual_seed(seed)
        self.actor = Actor(arm, snapshot)
        self.critic = Critic(FEATURES)
        self.critic.load_state_dict(saved_critic)
        self.lr = 1e-4 if arm == "D" else LR / 4
        self.opt = torch.optim.Adam((p for p in self.actor.parameters() if p.requires_grad), lr=self.lr)
        self.critic_opt = torch.optim.Adam(self.critic.parameters(), lr=LR)
        self.arm, self.seed, self.directory = arm, seed, folder
        self.jobs = job_stream(seed, arm)
        self.ticks = self.iterations = 0
        self.seconds = 0.
        self.states = {}

    def weights(self):
        return state_bytes(self.actor.state_dict())

    def save(self, milestone):
        if milestone in self.states:
            return
        self.states[milestone] = self.weights()
        checkpoint(self.directory / f"{self.arm}-{self.seed}-{self.ticks:07d}.pt",
                   self.arm, self.seed, self.ticks, self.actor, self.critic, self.opt, self.critic_opt)

    def block(self, pool, goal, target, log, time_limit):
        while self.ticks < goal and monotonic() < time_limit:
            begin = monotonic()
            remaining = goal - self.ticks
            batch = []
            for _ in range(min(48, max(1, remaining // MAX_PER_FIGHT))):
                raw, rng = next(self.jobs)
                j = stage_job(raw, rng, self.ticks / target)
                batch.append(replace(j, tick_limit=min(j.tick_limit or MAX_PER_FIGHT, remaining)))
            bouts = collect(pool, self.arm, self.weights(), batch, training=True)
            steps = sum(x.row["ticks"] for x in bouts)
            if steps > remaining or not steps:
                raise RuntimeError("interaction budget violation")
            self.iterations += 1
            paths = [b for b in bouts if b.trajectory]
            audit = (update(self.actor, self.opt, self.critic, self.critic_opt, paths, None,
                            seed=self.seed + self.iterations) if paths else {"decisions": 0})
            self.ticks += steps
            elapsed = monotonic() - begin
            self.seconds += elapsed
            log(dict(kind="update", arm=self.arm, seed=self.seed, ticks=self.ticks, sec=self.seconds,
                     result=metrics([b.row for b in bouts]), rivals=[b.row["rival"] for b in bouts], **audit))


def raw_eval(pool, out, log, *, arm, params, jobs, seed, tick, label, mode, rival=None):
    stamp = monotonic()
    games = collect(pool, arm, params, jobs, sampled=mode == "sampled", rival=rival)
    rows = [b.row for b in games]
    record = dict(kind="eval", arm=arm, seed=seed, ticks=tick, label=label, mode=mode,
                  rival_arm=None if rival is None else rival[0], result=metrics(rows), sec=monotonic()-stamp)
    print(json.dumps(dict(**record, rows=rows)), file=out, flush=True)
    log(record)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--ticks", type=int, default=220_000)
    p.add_argument("--seconds", type=int, default=1750)
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--seeds", nargs="+", type=int, default=SEEDS)
    p.add_argument("--smoke", action="store_true")
    args = p.parse_args()
    if min(args.ticks, args.seconds, args.workers) <= 0 or args.seconds > 1800:
        p.error("positive bounds and at most 1800 seconds are required")
    started = monotonic()
    limit = started + args.seconds
    torch.set_num_threads(1)
    snapshots = references()
    saved_critic = torch.load("out/critic-probe-independent-v1/pretrained.pt", map_location="cpu", weights_only=True)
    args.output.mkdir(parents=True, exist_ok=False)
    base = snapshots["B-73907"]
    (args.output / "config.json").write_text(json.dumps(dict(ticks=args.ticks, seconds=args.seconds, workers=args.workers,
        seeds=args.seeds, snapshots={k: sha256(v).hexdigest() for k,v in snapshots.items()}, schema=SPEC.manifest(),
        fresh_lr=1e-4, warm_lr=LR/4, critic_lr=LR, gamma=1, gae_lambda=.95), indent=2))
    if args.smoke:
        milestones = [args.ticks]
        monitored = tuple(evaluation_jobs(MONITOR[:1], 375_810_000, 1))
        final = monitored
    else:
        milestones = sorted({args.ticks//5, args.ticks//2, args.ticks})
        monitored = tuple(evaluation_jobs(MONITOR, 375_810_000, 2))
        final = tuple(evaluation_jobs(EVAL, 398_735_000, 4))
    foundation = tuple(replace(j, stratum="foundation") for j in
                       evaluation_jobs(("Passive", "Limited"), 401_200_000, 1 if args.smoke else 6))
    with (args.output / "progress.jsonl").open("x", buffering=1) as stream, \
         (args.output / "evaluation.jsonl").open("x", buffering=1) as out, \
         ProcessPoolExecutor(args.workers, mp_context=get_context("spawn"), initializer=initialize,
                             initargs=(snapshots,)) as pool:
        def log(record):
            row = dict(wall_seconds=monotonic() - started, **record)
            encoded = json.dumps(row)
            print(encoded, file=stream)
            if row["kind"] != "update" or row["ticks"] % 40_000 < 100:
                print(encoded, flush=True)

        arms = [Training(a, s, base, saved_critic, args.output) for s in args.seeds for a in ARMS]
        baseline = None
        for mode in ("sampled", "greedy"):
            raw_eval(pool, out, log, arm="A", params=baseline, jobs=final, seed=0, tick=0, label="final-bank", mode=mode)
        raw_eval(pool, out, log, arm="A", params=baseline, jobs=monitored, seed=0, tick=0, label="monitor", mode="sampled")
        for section in arms:
            section.save(0)
            if section.arm != "B":
                raw_eval(pool, out, log, arm=section.arm, params=section.states[0], jobs=monitored, seed=section.seed,
                         tick=0, label="monitor", mode="sampled")
            if section.arm == "D":
                for mode in ("sampled", "greedy"):
                    raw_eval(pool, out, log, arm="D", params=section.states[0], jobs=foundation, seed=section.seed,
                             tick=0, label="foundation", mode=mode)
        common = 0
        # Reserve time for final results. A stopped stage is archived but never silently compared as matched.
        reserve = 3 if args.smoke else 200
        for goal in milestones:
            for section in arms:
                section.block(pool, goal, args.ticks, log, limit - reserve)
                section.save(section.ticks)
            if any(a.ticks != goal for a in arms):
                break
            common = goal
            for section in arms:
                if monotonic() >= limit - reserve:
                    break
                raw_eval(pool, out, log, arm=section.arm, params=section.states[common], jobs=monitored, seed=section.seed,
                         tick=common, label="monitor", mode="sampled")
        if common:
            shared_direct = direct_jobs(403_950_000, 1 if args.smoke else 16)
            paired = (("B", "C"), ("C", "D"), ("D", "B"), ("B", "A"), ("C", "A"), ("D", "A"))
            for mode in ("sampled", "greedy"):
                for section in arms:
                    if monotonic() >= limit - 10:
                        break
                    raw_eval(pool, out, log, arm=section.arm, params=section.states[common], jobs=final, seed=section.seed,
                             tick=common, label="final-bank", mode=mode)
                if not args.smoke:
                    raw_eval(pool, out, log, arm="A", params=None, jobs=shared_direct, seed=0, tick=0,
                             label="head-to-head", mode=mode, rival=("A", None))
                    for section in arms:
                        if section.arm == "D":
                            raw_eval(pool, out, log, arm="D", params=section.states[common], jobs=foundation,
                                     seed=section.seed, tick=common, label="foundation", mode=mode)
                    for seed in args.seeds:
                        by_arm = {a.arm: a for a in arms if a.seed == seed}
                        for lhs, rhs in paired:
                            if monotonic() >= limit - 10:
                                break
                            a = by_arm[lhs]
                            rival = (rhs, None if rhs == "A" else by_arm[rhs].states[common])
                            raw_eval(pool, out, log, arm=lhs, params=a.states[common], jobs=shared_direct, seed=seed,
                                     tick=common, label="head-to-head", mode=mode, rival=rival)
        log(dict(kind="finished", common_ticks=common, totals={f"{s.arm}-{s.seed}":s.ticks for s in arms}))


if __name__ == "__main__":
    main()
