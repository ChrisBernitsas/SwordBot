"""Crossed scenarios and candidate objective for the next offline curriculum."""

from dataclasses import dataclass
import hashlib
from itertools import product
from pathlib import Path
from random import Random

from learning.bedwars_space import LOADOUT
from learning.pilot_env import LoadoutOptions
from learning.scripted_population import HOLDOUT_STYLES, TRAIN_STYLES
from physics.damage import Weapon
from physics.equipment import FULL_DIAMOND, Armor

TRAIN_SEED_BASE = 1 << 62
DEV_SEED_BASE, FINAL_SEED_BASE = 190_000_000, 191_000_000
REFERENCE_SHA256 = {
    "FrozenV3": "09f28f49101925eb727addad15b3ef32d081036d9f52c27199d93cf011632d7a",
    "FrozenApproach": "a7f06ce4d798a110d861535da1e30f179b45735d8644c0b6cba0652455972645",
}
REHEARSAL = ("Max", "Fixed")
HISTORICAL = ("FrozenV3", "FrozenApproach")
DISTANCE_BANDS = {"close": (2.6, 6.), "approach": (7., 10.), "long": (12., 16.)}
ARMOR_CROSS = tuple(product(("mixed", "diamond"), repeat=2))
RTT_RANGES = (
    ((0, 25), (0, 25)), ((0, 30), (80, 130)),
    ((80, 130), (0, 30)), ((55, 100), (95, 150)),
)
REWARD_GAMMA = 1.
POTENTIAL_SCALE = 0.08


@dataclass(frozen=True)
class MixedJob:
    seed: int
    side: int
    rival: str
    stratum: str
    band: str
    armor: tuple[str, str]
    rtt: tuple[tuple[int, int], tuple[int, int]]
    yaw: int
    hp: tuple[tuple[float, float], tuple[float, float]] = ((12., 20.), (12., 20.))
    potential_scale: float = 0.
    record_behavior: bool = False
    rival_sampled: bool = True
    equipment_focus: str | None = None
    equipment_override: tuple[tuple[Armor, Weapon], tuple[Armor, Weapon]] | None = None
    tick_limit: int | None = None

    def loadouts(self):
        if self.stratum == "anchor":
            return LoadoutOptions(), LoadoutOptions()
        return tuple(LoadoutOptions((FULL_DIAMOND,) if armor == "diamond" else LOADOUT.armor, hp,
                                    weapon_choices=LOADOUT.weapon_choices)
                     for armor, hp in zip(self.armor, self.hp, strict=True))


def mixed_job(seed, side, stratum, rival, *, potential_scale=0., record_behavior=False):
    geometry = Random(seed ^ 0xAD6EB3)
    conditions = Random(seed ^ 0xDC4814)
    band = "close" if stratum == "rehearsal" else geometry.choices(tuple(DISTANCE_BANDS), (15, 70, 15))[0]
    armor = tuple(conditions.choices(("mixed", "diamond"), (65, 35), k=2))
    latency = conditions.choices(RTT_RANGES, (45, 23, 23, 9))[0]
    return MixedJob(seed, side, rival, stratum, band, armor, latency, geometry.choice((20, 60, 100)),
                    potential_scale=potential_scale, record_behavior=record_behavior)


def training_jobs(rng, count, *, potential_scale=0.):
    """An episode seed owns separate streams for kit, geometry and rival selection."""
    for _ in range(count):
        seed = TRAIN_SEED_BASE + rng.randrange(1 << 52)
        side = rng.randrange(2)
        opponents = Random(seed ^ 0x29A63F)
        stratum = opponents.choices(("scripted", "historical", "rehearsal"), (65, 15, 20))[0]
        pool = {"scripted": tuple(TRAIN_STYLES), "historical": HISTORICAL, "rehearsal": REHEARSAL}[stratum]
        yield mixed_job(seed, side, stratum, opponents.choice(pool), potential_scale=potential_scale)


def evaluation_jobs(*, final=True):
    """Cross armor roles, range and actual RTT bands on disjoint seed banks."""
    base = FINAL_SEED_BASE if final else DEV_SEED_BASE
    rivals = (*HOLDOUT_STYLES, "Counterstep") if final else ("Reset", "BlockTrade", *REHEARSAL)
    pairs = 2 if final else 1
    cells = product(rivals, DISTANCE_BANDS, ARMOR_CROSS, RTT_RANGES, range(pairs))
    for index, (rival, band, armor, latency, replica) in enumerate(cells):
        for side in (0, 1):
            yield MixedJob(base + index, side, rival, "heldout" if final else "development",
                           band, armor, latency, (25, 70, 105)[(index + replica) % 3])
    # Keep conventional full-diamond anchors comparable with the old close suite.
    for rival in (*REHEARSAL, "Counterstep"):
        for i in range(64 if final else 8):
            for side in (0, 1):
                yield MixedJob(base + 10_000 + i, side, rival, "anchor", "close", ("diamond", "diamond"),
                               ((0, 75), (0, 75)), 40, ((20., 20.), (20., 20.)))


def transition_reward(outcome, player, previous_margin, current_margin, initial_total, *, scale=0.):
    """Use gamma 1. With shaping, the damage potential starts and ends at zero."""
    terminal = 0. if outcome is None else (1. if outcome.winner == player else -1.)
    potential = 0. if outcome is not None else current_margin
    return terminal + scale * (potential - previous_margin) / initial_total


def reference_paths(v3=Path("out/engagement-baselines/v3.pt"),
                    approach=Path("out/bedwars-overnight-mp-v1/checkpoint-008254.pt")):
    paths = (v3, approach)
    for role, path in zip(HISTORICAL, paths, strict=True):
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest != REFERENCE_SHA256[role]:
            raise ValueError(f"{role} SHA-256 mismatch at {path}")
    return paths
