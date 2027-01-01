"""Compare Y/X/Z axis clipping against the locally installed 1.8.9 JAR."""

from argparse import ArgumentParser
from pathlib import Path
from random import Random
from subprocess import run
from tempfile import TemporaryDirectory

from physics.terrain import BlockVolume, Terrain, bridge_arena


def compare_client_log(path):
    bridge = bridge_arena()
    world = Terrain(bridge.height,bridge.platforms,blocks=(BlockVolume((0,4,9),(1,7,10)),))
    count = 0
    maximum = 0.
    with path.open() as log:
        for line in log:
            if not line.startswith("terrain "):
                continue
            values = line.split()[1:]
            feet, velocity, stock = (tuple(map(float, values[i:i+3])) for i in (0,3,8))
            edge_sneak = values[6:8] == ["true", "true"]
            moved = world.move(feet,velocity,edge_sneak=edge_sneak)
            grounded = moved.clipped_y and velocity[1] < 0
            if grounded != (values[11] == "true"):
                raise AssertionError(f"stock grounding disagreed for {values}")
            maximum = max(maximum, *(abs(a-b) for a,b in zip(moved.position,stock,strict=True)))
            count += 1
    if not count or maximum > 1e-12:
        raise AssertionError(f"{count} stock movement cases with maximum disagreement {maximum}")
    print(f"{count} stock moveEntity bridge/edge/landing checks, maximum position discrepancy {maximum:g} blocks")


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("server_jar",type=Path)
    p.add_argument("--cases",type=int,default=512)
    p.add_argument("--client-log",type=Path,help="mapped ClientFidelityOracle output with bridge controls")
    args = p.parse_args()
    if args.cases < 1:
        p.error("expected a positive case count")
    bridge = bridge_arena()
    ledge = BlockVolume((-2,4,8),(2,5,12))
    wall = BlockVolume((0,4,1),(1,7,2))
    world = Terrain(bridge.height,bridge.platforms,blocks=(ledge,wall))
    bounds = " ".join(str(v) for b in world.solids for v in (*b.minimum,*b.maximum))
    rng = Random(388171)
    cases = [((.5,4.,1.),(0.,0.,.8)), ((.5,5.4,9.2),(0.,-.6,0.)),
             ((.5,4.,7.5),(.4,-.1,.3)), ((.5,4.,6.75),(.6,-.2,-.1))]
    cases.extend(((rng.uniform(-2,2),rng.uniform(3.4,7.4),rng.uniform(-1,11)),
                  tuple(rng.uniform(-1.25,1.25) for _ in range(3))) for _ in range(args.cases))
    data = "".join(" ".join(map(str,(*feet,*velocity,len(world.solids))))+" "+bounds+"\n"
                   for feet,velocity in cases)
    source = Path(__file__).resolve().parents[1]/"tests/reference/TerrainCollisionOracle.java"
    with TemporaryDirectory() as work:
        run(["javac","-cp",str(args.server_jar),"-d",work,str(source)],check=True)
        results = run(["java","-cp",f"{work}:{args.server_jar}","TerrainCollisionOracle"],
                      input=data,text=True,capture_output=True,check=True).stdout.splitlines()
    maximum = max(abs(a-float(b)) for (feet,v), row in zip(cases,results,strict=True)
                  for a,b in zip(world.move(feet,v).position,row.split(),strict=True))
    if maximum > 1e-12:
        raise AssertionError(f"axis oracle disagreement {maximum}")
    print(f"{len(cases)} actual JAR axis-clipping checks, maximum position discrepancy {maximum:g} blocks")
    if args.client_log is not None:
        compare_client_log(args.client_log)


if __name__ == "__main__":
    main()
