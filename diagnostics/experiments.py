"""Bounded input plans for the local integration runner."""

from dataclasses import dataclass
import random


TARGET = (-443.5, 4, -617.5)
GAPS_MS = (6, 15, 30, 45, 55, 75, 100, 150, 200)
EXPERIMENTS = ("click-burst", "movement", "targeting", "combat", "click-triple", "click-budget", "jump-timing", "jump-window")


@dataclass(frozen=True)
class Trial:
    experiment: str
    action: str
    yaw: int = 0
    ms: int = 0
    target: tuple[float, float, float] = TARGET
    pick: str = "ENTITY"


def plan(experiments, repeats, seed):
    rng = random.Random(seed)
    for experiment in experiments:
        if experiment == "click-burst":
            bursts = [Trial(experiment, "pair", yaw, gap, pick="MISS" if yaw else "ENTITY")
                      for yaw in (0, 30) for gap in GAPS_MS for _ in range(repeats)]
            rng.shuffle(bursts)
            yield from bursts
        elif experiment == "click-triple":
            triples = [Trial(experiment, "triple", yaw, gap, pick="MISS" if yaw else "ENTITY")
                       for yaw in (0, 30) for gap in (6, 12, 24, 55) for _ in range(repeats)]
            rng.shuffle(triples)
            yield from triples
        elif experiment == "click-budget":
            for _ in range(repeats):
                yield Trial(experiment, "quiet", yaw=30, pick="MISS")
                yield Trial(experiment, "cadence", yaw=30, ms=80, pick="MISS")
                yield Trial(experiment, "cadence-unlimited", yaw=30, ms=80, pick="MISS")
        elif experiment in ("jump-timing", "jump-window"):
            delays = (-1, 0, 35, 70, 105, 150) if experiment == "jump-timing" else (5, 12, 19, 26, 32)
            jumps = [Trial(experiment, "jump-probe", yaw=30, ms=delay, pick="MISS")
                     for delay in delays for _ in range(repeats)]
            rng.shuffle(jumps)
            yield from jumps
        elif experiment == "movement":
            yield from (Trial(experiment, "walk", 180, 450, pick="MISS") for _ in range(repeats))
        elif experiment == "targeting":
            for _ in range(repeats):
                for x, z, pick in ((-443.5, -616.125, "ENTITY"), (-443.5, -616.09375, "MISS"),
                                   (-443.125, -617.5, "ENTITY"), (-443.09375, -617.5, "MISS")):
                    yield Trial(experiment, "tap", target=(x, 4, z), pick=pick)
        elif experiment == "combat":
            yield from (Trial(experiment, "pair", ms=100) for _ in range(repeats))
        else:
            raise ValueError(f"Unknown experiment {experiment}")
