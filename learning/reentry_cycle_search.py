"""Staged complete-duel search for the simple re-entry cycle. Offline only."""

import argparse
from dataclasses import asdict, replace
from itertools import product
import json
from multiprocessing import get_context
from pathlib import Path
from random import Random

from learning import reentry_search as base
from learning.bedwars_mixed import ARMOR_CROSS, DISTANCE_BANDS, MixedJob, RTT_RANGES
from learning.combat_space import CombatInput
from learning.human_reentry import TunedSpacer
from learning.nextgen_rollout import play_cohort
from learning.reentry_cycle import CycleParameters, ReentryCycle
from learning.reentry_specialist import CappedScript, PARAMETER_PRESETS, ReentrySpecialist
from learning.sustained_overnight import AuditGame
from learning.sustained_resume import digest

TUNE, REFINE, SELECT, ASYMMETRIC, TEST = (1852001000+i*10000 for i in range(5))
CONTROLS = ("ReentryPressure", "ReentrySelective", "TunedSpacer")
SEARCH = dict(exit_gap=(6.,7.,8.,9.,10.), jump_gap=(5.1,5.8,6.4,7.,7.6), lead=(0.,3.,6.),
              coast_at=(2.7,3.2,3.6,4.1), block_at=(2.8,3.3,3.8), descent=(.02,.07,.15),
              block=("none","before","after","both"), attempts=(1,2,3), cadence=(1,2,3),
              back_delay=(0,1,2,4), turn_delay=(2,4,7,10), sprint=("hold","release","reset"),
              fallback=(False,True))


class CappedCycle(CappedScript):
    def act(self, obs):
        remaining, _ = self.budget.at(self.time_ns)
        action = self.controller.act(obs, remaining > 0)
        self.budget.spend(self.time_ns, action.attack_presses)
        return action


class CycleGame(AuditGame):
    window = None

    def measure_frame(self, frame):
        super().measure_frame(frame)
        policy = self.primary.controller
        if not isinstance(policy, ReentryCycle):
            return
        if policy.phase == "exit":
            self.window = False
        elif self.window is not True:
            self.stats.update(cycle_entries=1, successful_exits=policy.gap >= policy.p.exit_gap)
            self.window = True
        if self.window:
            self.stats["entry_damage_taken"] += sum(h.damage.applied_damage for h in frame.server.attacks
                if h.intent.attacker != self.player and h.damage.accepted)


def evaluate(task):
    label, settings, rival, seed, pairs, sampled, zero = task
    actor = base.ACTORS.get(rival)
    rows = []
    for batch in range(0,pairs,8):
        games = []
        for i in range(batch,min(batch+8,pairs)):
            cell = Random(seed+i)
            cap = 30 if zero else cell.choice((6, 12, 30, 30))
            latency = ((0,0),(0,0)) if zero else cell.choice(RTT_RANGES)
            armor = ("mixed","mixed") if seed == TUNE else cell.choice(ARMOR_CROSS)
            band = cell.choice(tuple(DISTANCE_BANDS))
            yaw = cell.choice((20,55,95))
            for slot in (0,1):
                job = MixedJob(seed+i,slot,rival,"cycle",band,armor,latency,yaw,
                               hp=((20.,20.),(20.,20.)),tick_limit=400)
                g = CycleGame(job,base.ACTORS["A162"],base.FROZEN,other=actor,sampled=sampled)
                init = g.players[slot].rng.getrandbits(48)
                if settings is not None:
                    script = CappedCycle(ReentryCycle(init, settings),cap)
                elif label == "TunedSpacer":
                    script = CappedScript(TunedSpacer(base.SPACER,init,yaw_cap=90),cap)
                else:
                    script = CappedScript(ReentrySpecialist(init,PARAMETER_PRESETS[label]),cap)
                g.primary = g.players[slot] = script
                if actor is not None:
                    g.players[1-slot].modern = CombatInput(replace(actor.spec,clicks_per_second=cap))
                games.append((g,cap))
        for bout,(g,cap) in zip(play_cohort([g for g,_ in games]),games,strict=True):
            rows.append(dict(bout.row,cap=cap,draw=g.outcome.winner is None and not bout.row["timeouts"]))
    return dict(arm=label,rival=rival,sampled=sampled,seed=seed,rows=rows)


def metrics(rows):
    s = base.score(rows)
    s["draws"] = sum(r["draw"] for r in rows)
    s["losses"] -= s["draws"]
    s["score"] += .5*s["draws"]/len(rows)
    total = lambda key: sum(r["stats"].get(key,0) for r in rows)
    ratio = lambda a,b: total(a)/max(1,total(b))
    s.update(cps=20*total("taps")/max(1,sum(r["ticks"] for r in rows)),
             damage_per_click=ratio("damage_dealt","taps"), accepted_per_click=ratio("accepted","taps"),
             critical_rate=ratio("criticals","accepted"), exit_success=ratio("successful_exits","cycle_entries"),
             received_per_entry=ratio("entry_damage_taken","cycle_entries"),
             entries=total("cycle_entries"), sprint_hits=total("sprint_hits"),
             blocked_incoming=total("blocked_incoming"), sprint_takeoffs=total("sprint_takeoffs"))
    return s


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--workers",type=int,default=6)
    p.add_argument("--scale",type=int,default=1)
    p.add_argument("--mechanics",action="store_true",help="matched one-change ablations at zero latency")
    args = p.parse_args()
    if min(args.workers,args.scale) < 1:
        p.error("expected positive scale and worker bounds")
    args.output.mkdir()
    rng = Random(88255)
    candidates = {"simple":CycleParameters()}
    candidates.update({f"sample-{i:02}":CycleParameters(**{k:rng.choice(v) for k,v in SEARCH.items()})
                       for i in range(32)})
    report = dict(hashes={k:digest(args.source/v) for k,v in base.ANCHORS.items()})
    with get_context("spawn").Pool(args.workers,base.initialize,(args.source,)) as pool, (
            args.output/"bouts.jsonl").open("x",buffering=1) as stream:
        def stage(seed, arms, pairs, enemies, modes, zero):
            params = {k:asdict(v) if v is not None else None for k,v in arms.items()}
            (args.output/f"params-{seed}.json").write_text(json.dumps(params,indent=2)+"\n")
            tasks = [(k,v,r,seed,pairs*args.scale,m,zero) for (k,v),r,m in product(arms.items(),enemies,modes)]
            by_arm = {k:[] for k in arms}
            cells = []
            for result in pool.imap_unordered(evaluate,tasks):
                print(json.dumps(result),file=stream)
                by_arm[result["arm"]].extend(result["rows"])
                cells.append(dict(arm=result["arm"],rival=result["rival"],sampled=result["sampled"],**metrics(result["rows"])))
            aggregate = {k:metrics(v) for k,v in by_arm.items()}
            report[str(seed)] = dict(arms=aggregate,cells=cells)
            (args.output/"summary.json").write_text(json.dumps(report,indent=2)+"\n")
            ranked = sorted(arms,key=lambda k:(aggregate[k]["score"],aggregate[k]["damage_margin"],k),reverse=True)
            print(json.dumps(dict(seed=seed,top=ranked[:5],duels=sum(r["n"] for r in aggregate.values()))),flush=True)
            return ranked

        if args.mechanics:
            parent = CycleParameters(exit_gap=10., jump_gap=7., lead=6., coast_at=2.7,
                                     descent=.15, block="after", cadence=1, sprint="reset", fallback=True)
            variants = dict(parent=parent, no_block=replace(parent,block="none"),
                            early_block=replace(parent,block="both"), later_back=replace(parent,back_delay=4),
                            keep_w_longer=replace(parent,coast_at=1.8), maintain_sprint=replace(parent,sprint="hold"),
                            earlier_turn=replace(parent,turn_delay=2), descending_only=replace(parent,fallback=False))
            stage(TEST+10000,variants,10,base.LEARNED,(True,),True)
            return

        ranked = stage(TUNE,candidates,4,base.LEARNED,(True,),True)
        neighborhood = {k:candidates[k] for k in ranked[:5]}
        for k in ranked[:5]:
            for n in range(4):
                names = rng.sample(list(SEARCH),3)
                neighborhood[f"{k}-local{n}"] = replace(candidates[k],**{name:rng.choice(SEARCH[name]) for name in names})
        ranked = stage(REFINE,neighborhood,5,base.LEARNED,(True,),True)
        selected = {k:neighborhood[k] for k in ranked[:5]}
        ranked = stage(SELECT,selected,10,base.LEARNED,(True,False),True)
        finalists = {k:selected[k] for k in ranked[:2]}
        report["finalists"] = {k:asdict(v) for k,v in finalists.items()}
        panel = {**finalists,**dict.fromkeys(CONTROLS)}
        stage(ASYMMETRIC,panel,12,base.LEARNED,(True,False),False)
        stage(TEST,panel,10,base.GENERAL,(True,),False)


if __name__ == "__main__":
    main()
