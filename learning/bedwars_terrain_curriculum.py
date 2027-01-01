"""Opt-in Bedwars kit and arena assignments for resident rollout preflights."""

from dataclasses import dataclass, replace
from random import Random

from learning.pilot_env import LoadoutOptions
from learning.terrain_arena import terrain_stage
from physics.damage import Weapon
from physics.equipment import Armor, ArmorMaterial, FULL_DIAMOND
from physics.terrain import BlockVolume, Platform, Terrain


KIT = {
    "leather-wood": LoadoutOptions((Armor(*(ArmorMaterial.LEATHER,)*4),), weapon=Weapon.WOOD_SWORD),
    "iron-wood": LoadoutOptions((Armor(ArmorMaterial.LEATHER, ArmorMaterial.LEATHER,
                                       ArmorMaterial.IRON, ArmorMaterial.IRON),), weapon=Weapon.WOOD_SWORD),
    "diamond-iron-sharp": LoadoutOptions((Armor(ArmorMaterial.LEATHER, ArmorMaterial.LEATHER,
                                                 ArmorMaterial.DIAMOND, ArmorMaterial.DIAMOND),),
                                        weapon=Weapon.IRON_SWORD, sharpness=1),
    "p4-diamond": LoadoutOptions((FULL_DIAMOND,), weapon=Weapon.DIAMOND_SWORD, sharpness=1, protection_epf=20),
}


def bounded_flat():
    walls = (
        BlockVolume((-25, 4, -25), (-24, 16, 25)),
        BlockVolume((24, 4, -25), (25, 16, 25)),
        BlockVolume((-24, 4, -25), (24, 16, -24)),
        BlockVolume((-24, 4, 24), (24, 16, 25)),
    )
    return Terrain(platforms=(Platform(-25, -25, 25, 25),), blocks=walls)


def irregular():
    world = Terrain(
        platforms=(Platform(-6,-11,4,-3), Platform(-3,-3,-1,1),
                   Platform(-4,1,2,5), Platform(1,5,3,8), Platform(-1,8,7,15)),
        blocks=(BlockVolume((-4,4,2),(-2,5,5)), BlockVolume((2,4,9),(3,6,12))),
    )
    return world, ((-2.5,4.,-6.5),(3.5,4.,10.5))


@dataclass(frozen=True)
class TerrainCurriculum:
    """Keep anchor fights identical and independently draw other kits and layouts."""

    stage: int = 0
    max_ticks: int = 1800
    enchants: bool = False
    p4_script_weight: int = 1
    rehearsal: int = 10

    def __post_init__(self):
        if (self.stage not in (0,1,2,3) or self.max_ticks < 1 or self.p4_script_weight < 1
                or self.rehearsal not in (10,15,20)):
            raise ValueError("invalid terrain stage, cap, P4 weight or rehearsal share")

    def __call__(self, job):
        if job.stratum == "rehearsal":
            return job, {}
        layouts, weights = (
            (("bounded",), (100,)),
            (("bounded","platform"), (90,10)),
            (("bounded","platform","bridge","ledge"), (80,7,8,5)),
            (("bounded","platform","bridge","ledge","wall","irregular"), (65,8,9,6,6,6)),
        )[self.stage]
        name = Random(job.seed ^ 0x6AB932).choices(layouts, weights)[0]
        if name == "bounded":
            world, spawns = bounded_flat(), None
        elif name == "irregular":
            world, spawns = irregular()
        else:
            world, spawns = terrain_stage(job, name)
        options = tuple(KIT) if self.enchants else ("leather-wood","iron-wood")
        rng = Random(job.seed ^ 0xEB50D2)
        names = tuple(rng.choices(options,(35,35,20,10),k=len(job.hp)) if self.enchants
                      else (rng.choice(options) for _ in job.hp))
        loadouts = tuple(replace(KIT[name], health=hp) for name,hp in zip(names,job.hp,strict=True))
        return replace(job, tick_limit=self.max_ticks, armor=names), dict(
            terrain=world, terrain_spawns=spawns, loadouts=loadouts, administrative_limit=True,
            guard_scripts=name!="bounded" and Random(job.seed ^ 0x771AB).random()<.5)
