"""Print console commands and replay geometry for a disposable localhost test world."""

from argparse import ArgumentParser
from dataclasses import asdict
import json

from physics.terrain import Platform, Terrain, bridge_arena

X, Z = -443, -620


def arena():
    source = bridge_arena()
    return Terrain(height=source.height, void_y=source.void_y, platforms=tuple(
        Platform(p.x_min+X, p.z_min+Z, p.x_max+X, p.z_max+Z) for p in source.platforms
    ))


def setup_commands(world):
    # The bounded clearing matches the entire scored falling corridor.
    low_x, high_x = min(p.x_min for p in world.platforms), max(p.x_max for p in world.platforms)
    low_z, high_z = min(p.z_min for p in world.platforms), max(p.z_max for p in world.platforms)
    yield "gamerule naturalRegeneration false"
    yield f"fill {low_x-12} 0 {low_z-12} {high_x+11} {world.height} {high_z+11} air"
    for p in world.platforms:
        y = world.height-1
        yield f"fill {p.x_min} {y} {p.z_min} {p.x_max-1} {y} {p.z_max-1} stone"


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("format", choices=("commands", "layout"))
    args = parser.parse_args()
    world = arena()
    if args.format == "commands":
        print("\n".join(setup_commands(world)))
    else:
        print(json.dumps(asdict(world), indent=2))


if __name__ == "__main__":
    main()
