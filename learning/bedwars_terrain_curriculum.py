"""Opt-in Bedwars kit and arena assignments for resident rollout preflights."""

from dataclasses import dataclass, replace
from random import Random

from learning.pilot_env import LoadoutOptions
from learning.terrain_arena import terrain_stage
from physics.damage import Weapon
from physics.equipment import Armor, ArmorMaterial, FULL_DIAMOND
from physics.terrain import BlockVolume, Platform, Terrain, bridge_arena, elongated_platform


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
    edge_mix: str | None = None
    elongated: bool = False
    varied_contested: bool = False

    def __post_init__(self):
        if (self.stage not in (0,1,2,3) or self.max_ticks < 1 or self.p4_script_weight < 1
                or self.elongated and self.stage == 0 or self.varied_contested and not self.elongated
                or self.rehearsal not in (10,15,20) or self.edge_mix not in (None,"centered","contested")):
            raise ValueError("invalid terrain stage, cap, P4 weight or rehearsal share")

    def course(self, job):
        if job.stratum == "rehearsal":
            return "rehearsal"
        layouts, weights = (
            (("bounded",), (100,)),
            (("bounded","platform"), (90,10)),
            (("bounded","platform","bridge","ledge"), (80,7,8,5)),
            (("bounded","platform","bridge","ledge","wall","irregular"), (65,8,9,6,6,6)),
        )[self.stage]
        if self.elongated:
            layouts = ("bounded", "platform", "elongated", "edge", "wide-bridge", "ledge", "narrow")
            weights = ((60,10,10,15,5,0,0), (55,10,10,15,5,5,0),
                       (50,10,10,15,5,5,5))[self.stage - 1]
        elif self.edge_mix:
            layouts, weights = (
                (("bounded","platform"), (70,30)),
                (("bounded","platform","edge","wide-bridge"), (70,10,15,5)),
                (("bounded","platform","edge","wide-bridge","ledge"), (65,10,15,5,5)),
                (("bounded","platform","edge","wide-bridge","ledge","irregular"), (60,10,15,5,5,5)),
            )[self.stage]
            if self.edge_mix == "centered":
                layouts = tuple("platform" if name == "edge" else name for name in layouts)
        course = Random(job.seed ^ 0x6AB932).choices(layouts, weights)[0]
        if self.varied_contested and course == "bounded" and Random(job.seed ^ 0x48AF0).randrange(weights[0]) < 10:
            return "edge"
        return course

    def __call__(self, job):
        name = self.course(job)
        if name == "rehearsal":
            return job, {}
        approach = ((0., 0.), (0., 0.))
        if name == "bounded":
            world, spawns = bounded_flat(), None
        elif name == "irregular":
            world, spawns = irregular()
        elif name == "wide-bridge":
            world, spawns = wide_bridge(job.seed)
        elif name == "elongated":
            world, spawns = long_course(job.seed)
        elif name == "narrow":
            world, spawns = narrow_course(job.seed)
        elif name == "ledge" and (self.edge_mix or self.elongated):
            world, spawns = wide_ledge(job.seed)
        elif name == "edge":
            world, _ = terrain_stage(job, "platform")
            rng = Random(job.seed ^ 0x0C412)
            index, exposed = rng.randrange(144), rng.randrange(2)
            if self.varied_contested:
                spawns, _, _ = varied_contested_spawns(world, index, exposed)
                approach = tuple((rng.choice((-.09, 0., .09, .16)), rng.choice((-.08, 0., .08)))
                                 for _ in range(2))
            else:
                spawns, _, _ = contested_spawns(world, index, exposed)
        else:
            world, spawns = terrain_stage(job, name)
        options = tuple(KIT) if self.enchants else ("leather-wood","iron-wood")
        rng = Random(job.seed ^ 0xEB50D2)
        names = tuple(rng.choices(options,(35,35,20,10),k=len(job.hp)) if self.enchants
                      else (rng.choice(options) for _ in job.hp))
        loadouts = tuple(replace(KIT[name], health=hp) for name,hp in zip(names,job.hp,strict=True))
        return replace(job, tick_limit=self.max_ticks, armor=names), dict(
            terrain=world, terrain_spawns=spawns, approach_motion=approach, loadouts=loadouts, administrative_limit=True,
            guard_scripts=name!="bounded" and Random(job.seed ^ 0x771AB).random()<.5)


def wide_bridge(index, room=7):
    length = (8,10)[index%2]
    world = bridge_arena(width=(4,5,6)[index%3],length=length,room=room)
    return world, ((.5,4.,-2.5),(.5,4.,length+2.5))


def wide_ledge(index, room=7):
    world, (near, far) = wide_bridge(index, room)
    end = world.platforms[-1]
    slab = BlockVolume((end.x_min,4,end.z_min+1),(end.x_max,5,end.z_max))
    return replace(world,blocks=(slab,)), (near, (far[0],far[1]+1,far[2]))


def varied_contested_spawns(world, index, exposed):
    return contested_spawns(world, index, exposed, varied=True)


def contested_spawns(world, index, exposed, *, varied=False):
    platform = world.platforms[0]
    axis = index % 2
    sign = (-1,1)[(index//2)%2]
    bounds = ((platform.x_min, platform.x_max),(platform.z_min, platform.z_max))
    margin = (.7,1.25,2.15)[(index//4)%3]
    if varied:
        margin = (.55, 1.1, 1.8, 2.7, 3.5, 4.5)[(index * 5 + index // 6) % 6]
    feet = [.5,float(world.height),.5]
    feet[2*axis] = bounds[axis][sign>0]-sign*margin
    inner = feet.copy()
    inner[2*axis] -= sign * (2.4, 3.0, 4.1)[(index//3)%3]
    inner[2*(1-axis)] += ((-2., -1., 0., 1., 2.) if varied else (-.85,0.,.85))[index % (5 if varied else 3)]
    if varied:
        for i, (low, high) in enumerate(bounds):
            inner[2*i] = min(high-.4, max(low+.4, inner[2*i]))
    seats = (tuple(feet),tuple(inner))
    return (seats if exposed == 0 else seats[::-1]), axis, sign


def long_course(seed, *, held_out=False):
    rng = Random(seed ^ 0x338B71)
    dimensions = ((14, 52), (10, 64), (18, 36), (8, 46)) if held_out else (
        (12, 60), (10, 48), (16, 40), (8, 32))
    width, length = rng.choice(dimensions)
    margins = (.65, 1.25, 2.15, 3.5, width / 2)
    return elongated_platform(width=width, length=length, height=rng.choice((32, 64, 96)),
                              distance=rng.choice((4., 8., 12., 16., 20.)),
                              edge_margins=tuple(rng.choices(margins, k=2)),
                              reflected=rng.choice((False, True)), rotated=rng.choice((False, True)))


def narrow_course(seed, *, held_out=False):
    length = (9, 13)[seed % 2] if held_out else (8, 12)[seed % 2]
    world = bridge_arena(width=(2, 3)[(seed // 2) % 2], length=length, room=7, void_y=2.)
    return world, ((.5, 4., -2.5), (.5, 4., length + 2.5))
