"""Independent retention and wide-platform review for the bounded combat pilots."""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from itertools import product
import json
from multiprocessing import get_context
from pathlib import Path

import torch

from learning import combat_stage0_review as baseline
from learning.bedwars_mixed import MixedJob
from learning.bedwars_terrain_curriculum import irregular
from learning.terrain_arena import terrain_stage
from learning.nextgen_rollout import DecisionClient, play_cohort, sample_actions
from learning.overnight_checkpoint_review import ReviewGame, scenario_cell
from physics.duel import Duel, DuelAction, DuelConfig, EndReason, PlayerSetup, TargetingYaw, VelocityUpdate
from physics.movement import ClientMovement, MovementInput
from physics.scheduler import DuelScheduler, Packet, Stage
from physics.terrain import Platform, Terrain
from physics.timing import LinkTiming, TickClock

SEED = 205_512_800
RIVALS = ("A223", "B223", "P4", "HumanReentryLive")
CAPS = (6, 12, 30)
LOW_TOLERANCE = .05
CELL_TOLERANCE = 1/12
RIVAL_TOLERANCE = .25
MS = 1_000_000


class PlatformGame(ReviewGame):
    """Attribute void exits by the last stable support loss and recent melee."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.last_impulse = [-1000, -1000]
        self.initial_exit = [None, None]

    def measure_frame(self, frame):
        super().measure_frame(frame)
        for event in frame.packets:
            if event.stage is Stage.APPLIED and isinstance(event.packet.payload, VelocityUpdate):
                self.last_impulse[event.packet.player] = self.ticks
        for i, state in enumerate(self.scheduler.duel.server):
            if state.on_ground:
                self.initial_exit[i] = None
            elif state.feet[1] < self.scheduler.duel._world.height and self.initial_exit[i] is None:
                self.initial_exit[i] = self.ticks
        if self.outcome and self.outcome.reason is EndReason.VOID:
            for i in (0, 1):
                recorded = self.scheduler.duel.server[i].feet[1] < self.scheduler.duel._world.void_y
                if not recorded:
                    continue
                role = "own" if i == self.player else "opponent"
                edge = self.initial_exit[i]
                assisted = edge is not None and -2 <= edge-self.last_impulse[i] <= 15
                self.stats[f"{role}_void"] += 1
                self.stats[f"{role}_void_recent_melee"] += assisted
                self.stats[f"{role}_void_no_recent_melee"] += not assisted


def platform(i):
    # Held-out sizes and orientations outside the training rectangle.
    which = i % 3
    size = ((12, 17), (19, 13), (16, 16))[which]
    x, z = size
    world = Terrain(platforms=(Platform(-(x//2), -(z//2), (x+1)//2, (z+1)//2),))
    spawns = ((.5,4.,-4.),(.5,4.,4.)) if which == 0 else (
        ((-4.,4.,.5),(4.,4.,.5)) if which == 1 else ((-3.5,4.,-3.5),(3.5,4.,3.5)))
    return world, spawns, f"{x}x{z}"


def fight(task):
    label, rival, course, cap, start, count, seed = task
    actor, other = baseline.ACTORS[label], baseline.ACTORS.get(rival)
    baseline.set_cap(actor, cap)
    if other is not None:
        baseline.set_cap(other, cap)
    games, layouts = [], []
    for i in range(start, start + count):
        band, armor, rtt = scenario_cell(i)
        if course == "platform":
            world, spawns, layout = platform(i)
            settings = dict(terrain=world, terrain_spawns=spawns)
        for side in (0, 1):
            job = MixedJob(seed+i, side, rival, "stage1-development", band, armor, rtt,
                           (25, 60, 100)[i%3], tick_limit=480)
            if course != "platform":
                layout, settings = course, {}
                if course != "flat":
                    world, spawns = irregular() if course == "irregular" else terrain_stage(job, course)
                    settings = dict(terrain=world, terrain_spawns=spawns)
            games.append(PlatformGame(job, actor, baseline.FROZEN, other=other, sampled=True,
                                      combat_rules=baseline.RULES, **settings))
            layouts.append(layout)
    return [dict(label=label, course=course, cap=cap, layout=layout, **bout.row)
            for layout, bout in zip(layouts, play_cohort(games), strict=True)]


def edge_geometry(i, side, varied=False):
    world, _, layout = platform(i)
    p = world.platforms[0]
    axis = i % 2
    direction = 1 if (i//2 + side) % 2 else -1
    distance = (.65, 1.15, 1.65, 2.15)[(i//3) % 4]
    if varied:
        distance = (.45,.85,1.25,1.65,2.05,2.45)[i % 6]
    bounds = ((p.x_min,p.x_max),(p.z_min,p.z_max))
    boundary = bounds[axis][int(direction > 0)]
    feet = [.5,4.,.5]
    feet[2*axis] = boundary-direction*distance
    opponent = feet.copy()
    opponent[2*axis] -= direction*2.7
    yaw = ((-90.,90.),(0.,180.))[axis][int(direction > 0)]
    # Face toward the platform interior. Both mild and sprint-size impulses.
    raw = [0, 2886, 0]
    raw[2*axis] = direction * (3199 if (i//2)%2 else 7199)
    if varied:
        raw[1] = (2240,2886)[(i//3)%2]
        raw[2*axis] = direction*(3199,4800,7199)[(i//6)%3]
        raw[2*(1-axis)] = (0,1200,-1200)[(i//2)%3]
    return world, layout, tuple(feet), tuple(opponent), yaw, tuple(raw), axis, direction, distance


@torch.no_grad()
def edge(task, *, controller_factory=None):
    label, i, side, seed, varied, repeat = task
    world, layout, feet, opponent, yaw, raw, axis, direction, distance = edge_geometry(i, side, varied)
    start_yaw = yaw + ((0.,90.,-90.,180.)[(i//2)%4] if varied else 0.)
    player = PlayerSetup(ClientMovement(feet,(0.,-.0784,0.),True), yaw=start_yaw)
    peer = PlayerSetup(ClientMovement(opponent,(0.,-.0784,0.),True), yaw=yaw+180)
    duel = Duel(*((player,peer) if side == 0 else (peer,player)), seed=seed+i,
                config=DuelConfig(terrain=world,max_ticks=72,administrative_limit=True,
                                  targeting_yaw=TargetingYaw.BODY,combat_rules=baseline.RULES))
    phases = (TickClock((2+i%7)*MS), TickClock((24+i%11)*MS))
    links = (LinkTiming((8+i%3*9)*MS,(12+i%4*9)*MS),
             LinkTiming((15+i%4*7)*MS,(20+i%3*12)*MS))
    clock = DuelScheduler(duel, client_clocks=phases, links=links, timing_seed=seed+i, client_feedback=True)
    clock._events = []
    clock._send(Packet(side,False,VelocityUpdate(side,raw)),0)
    client = None
    controller = controller_factory(label, seed+i, world) if controller_factory else None
    if controller is None and label not in ("idle", "inward"):
        actor = baseline.ACTORS[label]
        baseline.set_cap(actor, 12)
        client = DecisionClient(actor, seed+i, world)

    received = False

    def action(player_id, _, obs):
        nonlocal received
        if player_id != side:
            return DuelAction()
        received |= any(p.stage is Stage.APPLIED and isinstance(p.packet.payload,VelocityUpdate)
                        and p.packet.player==side for p in clock._events)
        if not received or label == "idle":
            return DuelAction()
        if label == "inward":
            movement = obs.own.movement
            margin = distance - direction*(movement.position[2*axis]-feet[2*axis])
            forward = not varied or not movement.on_ground or margin < 3.
            return DuelAction(MovementInput(forward=forward,sprint=varied and forward),yaw,0.)
        if controller is not None:
            return replace(controller(obs), attack_presses=0, attack_held=False)
        values = client.encode(obs,clock.feedback(side))
        choices, _ = sample_actions(client.actor,torch.tensor([values]),[client],True)
        # The opponent is idle. Suppress taps in this isolated recovery probe
        # while keeping all locomotion, item-use and aim controls.
        cmd = client.action(obs,tuple(choices[0].tolist()))
        return replace(cmd, attack_presses=0, attack_held=False)

    peak = 0.
    grounded = 0
    for tick in range(72):
        if duel.outcome is not None:
            break
        if repeat and tick == 10:
            clock._send(Packet(side,False,VelocityUpdate(side,raw)),tick*50*MS)
        clock.step_observed(action)
        state = duel.server[side]
        peak = max(peak,direction*(state.feet[2*axis]-feet[2*axis]))
        grounded = grounded+1 if received and state.on_ground else 0
    if not received:
        raise RuntimeError("edge control did not apply its initial impulse")
    return dict(label=label,layout=layout,trial=i,side=side,seed=seed+i,distance=distance,raw=raw,
                repeat=repeat,outward_peak=peak,void=duel.outcome.reason is EndReason.VOID,
                recovered=duel.outcome.reason is not EndReason.VOID and grounded>=5)


def score(rows):
    return sum(1. if r["outcome"]=="win" else .5 if r["outcome"] in ("draw","timeout") else 0.
               for r in rows)/len(rows)


def retention(rows):
    groups = defaultdict(list)
    for row in rows:
        if row["course"] == "flat":
            groups[row["label"]].append(row)
    report = {}
    for lineage, suffix in product("AB", ("576","end")):
        label = f"{lineage}-{suffix}"
        candidate, original = groups[label], groups[f"{lineage}-start"]
        caps = {c: score([r for r in candidate if r["cap"]==c])-score([r for r in original if r["cap"]==c]) for c in CAPS}
        rivals = {rival: score([r for r in candidate if r["rival"]==rival and r["cap"]<30])
                  - score([r for r in original if r["rival"]==rival and r["cap"]<30]) for rival in RIVALS}
        low = (caps[6]+caps[12])/2
        report[label] = dict(low_delta=low,cap_deltas=caps,low_rival_deltas=rivals,
                             passes=(low>=-LOW_TOLERANCE and min(caps.values())>=-CELL_TOLERANCE-1e-9
                                     and min(rivals.values())>=-RIVAL_TOLERANCE))
    return report


def prepare(run, stage1, out, artifact_root, comparison=False):
    source = Path(artifact_root) / "out/resident-league-review-models"
    models = {name:str(source/f"{name}.pt") for name in ("A223","B223")}
    terminal = baseline.read_rows(run/"progress.jsonl")[-1]
    if terminal["kind"] != "finished":
        raise ValueError("requires a clean Stage 0 run")
    if stage1 is None:
        jobs = [(tag,run,i) for tag,i in (("start",0),("576",576),("end",terminal["iteration"]))]
    else:
        last = baseline.read_rows(stage1/"progress.jsonl")[-1]
        if last["kind"] != "finished":
            raise ValueError("requires a clean Stage 1 run")
        jobs = [("selected",stage1,0),("stage1",stage1,last["iteration"]),("start",run,0)]
        if comparison:
            jobs = [job for job in jobs if job[0] != "selected"] + [("mid",stage1,128)]
    for tag, root, cut in jobs:
        state = torch.load(root/"archive"/f"round-{cut:05d}.pt",map_location="cpu",weights_only=True)
        for lineage, weights in zip("AB",state["lineages"],strict=True):
            label = f"{lineage}-{tag}"
            path = out/f"{label}.pt"
            torch.save({k:weights[k] for k in ("actor","schema","terrain")},path)
            models[label] = str(path)
    return models


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage0",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--stage1",type=Path)
    p.add_argument("--pairs",type=int,default=12)
    p.add_argument("--workers",type=int,default=6)
    p.add_argument("--comparison",action="store_true",help="fresh midpoint and endpoint comparison with repeat impulses")
    a = p.parse_args()
    if a.comparison and a.stage1 is None:
        p.error("--comparison requires --stage1")
    if min(a.pairs,a.workers)<1:
        p.error("use positive evaluation bounds")
    out = a.output.resolve()
    out.mkdir()
    cfg = json.loads((a.stage0/"config.json").read_text())
    models = prepare(a.stage0,a.stage1,out,cfg["artifact_root"],a.comparison)
    labels = tuple(name for name in models if name not in RIVALS)
    seed = SEED if a.stage1 is None else SEED+500_000
    if a.comparison:
        seed += 1_000_000
    plan = dict(models=models,seed=seed,pairs=a.pairs,rivals=RIVALS,caps=CAPS,
                varied_impulses=a.stage1 is not None, repeat_impulses=a.comparison,
                gates=dict(low=LOW_TOLERANCE,cap=CELL_TOLERANCE,rival=RIVAL_TOLERANCE))
    (out/"plan.json").write_text(json.dumps(plan,indent=2)+"\n")
    tasks = [(label,rival,course,cap,start,min(6,a.pairs-start),seed)
             for label,rival,course,cap in product(labels,RIVALS,("flat","platform"),CAPS)
             if course=="flat" or cap==12
             for start in range(0,a.pairs,6)]
    with ProcessPoolExecutor(a.workers,mp_context=get_context("spawn"),initializer=baseline.initialize,
          initargs=(models,cfg["artifact_root"],cfg["combat_profiles"]["vanilla"])) as pool:
        with (out/"duels.jsonl").open("x",buffering=1) as stream:
            for rows in pool.map(fight,tasks):
                for row in rows:
                    print(json.dumps(row),file=stream)
        if a.stage1 is None:
            (out/"retention.json").write_text(json.dumps(retention(baseline.read_rows(out/"duels.jsonl")),indent=2)+"\n")
        with (out/"edge.jsonl").open("x",buffering=1) as stream:
            tasks = ((label,i,side,seed+1000,a.stage1 is not None,repeat) for label,i,side,repeat in product(
                (*labels,"idle","inward"),range((3 if a.stage1 is not None else 2)*a.pairs),(0,1),(False,True) if a.comparison else (False,)))
            for row in pool.map(edge,tasks,chunksize=4):
                print(json.dumps(row),file=stream)


if __name__ == "__main__":
    main()
