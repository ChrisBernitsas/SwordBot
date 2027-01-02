"""Print console commands and replay geometry for a disposable localhost test world."""

from argparse import ArgumentParser
from dataclasses import asdict
import json

from physics.terrain import BlockVolume, Platform, Terrain, bridge_arena, elongated_platform

X, Z = -443, -620


def arena(layout="bridge"):
    if layout == "elongated-platform":
        world, _ = elongated_platform()
        return Terrain(height=world.height,void_y=world.void_y,platforms=tuple(
            Platform(p.x_min+X,p.z_min+Z,p.x_max+X,p.z_max+Z) for p in world.platforms))
    if layout == "managed-platform":
        return Terrain(platforms=(Platform(-452,-623,-436,-605),))
    if layout == "managed-wide-bridge":
        source = bridge_arena(width=4,length=8,room=7)
        return Terrain(platforms=tuple(Platform(p.x_min-444,p.z_min-616,p.x_max-444,p.z_max-616)
                                       for p in source.platforms))
    if layout == "drop":
        return Terrain(platforms=(Platform(X-7,Z-6,X+8,Z+7),),
                       blocks=(BlockVolume((X-3,4,Z-1),(X,7,Z+2)),
                               BlockVolume((X+3,4,Z-1),(X+6,9,Z+2))))
    if layout == "irregular":
        from learning.bedwars_terrain_curriculum import irregular
        world, _ = irregular()
        return Terrain(platforms=tuple(Platform(p.x_min+X,p.z_min+Z,p.x_max+X,p.z_max+Z)
                                       for p in world.platforms),
                       blocks=tuple(BlockVolume((b.minimum[0]+X,b.minimum[1],b.minimum[2]+Z),
                                                (b.maximum[0]+X,b.maximum[1],b.maximum[2]+Z))
                                    for b in world.blocks))
    source = bridge_arena()
    extra = {
        "bridge": (),
        "ledge": (BlockVolume((X-2,4,Z+9),(X+2,5,Z+13)),),
        "wall": (BlockVolume((X,4,Z+9),(X+1,7,Z+10)),),
    }[layout]
    return Terrain(height=source.height, void_y=source.void_y, blocks=extra, platforms=tuple(
        Platform(p.x_min+X, p.z_min+Z, p.x_max+X, p.z_max+Z) for p in source.platforms
    ))


def setup_commands(world):
    # The bounded clearing matches the entire scored falling corridor.
    low_x, high_x = min(p.x_min for p in world.platforms), max(p.x_max for p in world.platforms)
    low_z, high_z = min(p.z_min for p in world.platforms), max(p.z_max for p in world.platforms)
    yield "gamerule naturalRegeneration false"
    span = (high_x-low_x+24)*(high_z-low_z+24)
    if span > 32768:
        raise ValueError("clearing footprint exceeds the vanilla fill limit")
    slice_height = 32768//span
    for bottom in range(0,world.height+1,slice_height):
        top = min(world.height,bottom+slice_height-1)
        yield f"fill {low_x-12} {bottom} {low_z-12} {high_x+11} {top} {high_z+11} air"
    ceiling = max([7,*[b.maximum[1] for b in world.blocks]])
    if ceiling > world.height:
        yield f"fill {low_x} {world.height} {low_z} {high_x-1} {ceiling-1} {high_z-1} air"
    for b in world.blocks:
        x,y,z = b.minimum
        a,h,c = b.maximum
        yield f"fill {x} {y} {z} {a-1} {h-1} {c-1} stone"
    for p in world.platforms:
        y = world.height-1
        yield f"fill {p.x_min} {y} {p.z_min} {p.x_max-1} {y} {p.z_max-1} stone"


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("format", choices=("commands", "layout"))
    parser.add_argument("--layout",choices=("bridge","ledge","wall","drop","irregular","managed-platform","managed-wide-bridge","elongated-platform"),default="bridge")
    args = parser.parse_args()
    world = arena(args.layout)
    if args.format == "commands":
        print("\n".join(setup_commands(world)))
    else:
        print(json.dumps(asdict(world), indent=2))


if __name__ == "__main__":
    main()
