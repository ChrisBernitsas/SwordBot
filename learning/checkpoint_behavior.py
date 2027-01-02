"""Matched offline approach and combat-sequence audit for six frozen V2 checkpoints."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from itertools import product
import json
from multiprocessing import get_context
from pathlib import Path

from diagnostics.compmc_duel import MODELS
from learning import combat_stage0_review as review
from learning.bedwars_mixed import MixedJob
from learning.combat_stage1_review import PlatformGame
from learning.curriculum_env import bearing
from learning.nextgen_rollout import play_cohort
from learning.overnight_checkpoint_review import scenario_cell
from learning.sustained_resume import digest
from physics.duel import AttackIntent, VelocityUpdate
from physics.scheduler import ArmSwing, SprintAction, Stage, SwordUse
from physics.terrain import Platform, Terrain

LABELS = ("A-q2", "B-final", "A-low245", "B-low245", "A-cont611", "B-cont611")
SEED = 217_340_000
MS = 1_000_000
FLOOR = Terrain(platforms=(Platform(-128, -128, 128, 128),))


class BehaviorGame(PlatformGame):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.decisions = []
        self.servers = []
        self.client_ticks = []
        self.wire = []

    def measure_action(self, obs, action):
        super().measure_action(obs, action)
        move = action.movement
        _, _, _, gap, _, _ = bearing(obs)
        self.decisions.append(dict(ns=self.scheduler.feedback(self.player).time_ns, gap=gap,
            yaw=action.yaw-obs.own.yaw, pitch=action.pitch-obs.own.pitch, pitch_after=action.pitch,
            ground=obs.own.movement.on_ground, sprint=obs.own.movement.sprinting,
            block=obs.own.blocking, taps=action.attack_presses,
            keys=dict(w=move.forward,s=move.back,a=move.left,d=move.right, jump=move.jump,
                      sneak=move.sneak,sprint=move.sprint,use=bool(action.right_click and action.right_click.held))))

    def measure_frame(self, frame):
        super().measure_frame(frame)
        attacks = iter(frame.server.attacks)
        for event in frame.packets:
            packet = event.packet
            payload = packet.payload
            if event.stage is Stage.PROCESSED and isinstance(payload, AttackIntent):
                hit = next(attacks)
                assert hit.intent == payload
                if hit.damage.accepted:
                    self.servers.append(dict(ns=event.time_ns, seq=event.sequence, kind="hit", own=packet.player==self.player,
                        sprint=hit.damage.sprint_bonus, critical=hit.damage.critical_eligible,
                        override=not hit.damage.base_knockback, blocking=hit.damage.target.blocking,
                        hp=hit.damage.applied_damage))
            elif packet.player != self.player:
                continue
            elif event.stage is Stage.PROCESSED and isinstance(payload, SprintAction):
                self.servers.append(dict(ns=event.time_ns, seq=event.sequence, kind="sprint", active=payload.active))
            elif event.stage is Stage.APPLIED and isinstance(payload, VelocityUpdate):
                self.wire.append(dict(ns=event.time_ns, kind="velocity", vector=payload.wire))
            elif event.stage is Stage.GENERATED and isinstance(payload, (AttackIntent, ArmSwing, SwordUse)):
                self.wire.append(dict(ns=event.time_ns, kind=type(payload).__name__))
        assert next(attacks, None) is None
        for tick in frame.clients:
            if tick.player == self.player:
                state = tick.state
                self.client_ticks.append(dict(ns=tick.time_ns, jump=state.movement.jump_ticks==10,
                    sprint=state.movement.sprinting, block=state.blocking, ground=state.movement.on_ground))

    def result(self):
        bout = super().result()
        bout.row.update(decisions=self.decisions, handlers=self.servers, client=self.client_ticks, wire=self.wire)
        return bout


def fight(task):
    label,rival,distance,mode,pairs = task
    actor, other = review.ACTORS[label], review.ACTORS[rival]
    games = []
    for i, seat in product(range(pairs), (0,1)):
        band, armor, rtt = scenario_cell(i)
        yaw = (15, 60, 100)[i%3]
        # Scenario RNG mirrors slot scheduling. Swap fixed spawn ends for terrain-backed starts.
        spawns = ((.5,4.,-distance/2),(.5,4.,distance/2))[::(-1 if seat else 1)]
        job = MixedJob(SEED+i, seat, rival, "checkpoint-behavior", band, armor, rtt, yaw, tick_limit=480)
        games.append(BehaviorGame(job, actor, {}, other=other, sampled=mode=="sampled",
                                  terrain=FLOOR, terrain_spawns=spawns, combat_rules=review.RULES))
    return [dict(label=label,distance=distance,mode=mode,**bout.row) for bout in play_cohort(games)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("--pairs",type=int,default=6)
    parser.add_argument("--workers",type=int,default=8)
    args = parser.parse_args()
    if min(args.pairs,args.workers)<1:
        parser.error("pairs and workers must be positive")
    root = Path.cwd()
    cfg = json.loads((root/"out/terrain-cps-continuation-30m/config.json").read_text())
    models = {name:str((root/MODELS[name][1]).resolve()) for name in LABELS}
    args.output.mkdir()
    (args.output/"plan.json").write_text(json.dumps(dict(seed=SEED,pairs=args.pairs,models=models,
        sha256={name:digest(Path(path)) for name,path in models.items()},
        caps=(30,30), rivals=LABELS[:2], modes=("greedy","sampled"), distance=(6,10,15,20)),indent=2)+"\n")
    tasks = (cell+(args.pairs,) for cell in product(LABELS,LABELS[:2],(6,10,15,20),("greedy","sampled"))
             if cell[0]!=cell[1])
    with ProcessPoolExecutor(args.workers,mp_context=get_context("spawn"),initializer=review.initialize,
                             initargs=(models,cfg["artifact_root"],cfg["combat_profiles"]["vanilla"])) as pool:
        with (args.output/"bouts.jsonl").open("x",buffering=1) as stream:
            for rows in pool.map(fight,tasks):
                for row in rows:
                    print(json.dumps(row,separators=(",",":")),file=stream)


if __name__ == "__main__":
    main()
