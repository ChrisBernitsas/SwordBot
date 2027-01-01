"""Prepare and run a fresh working evaluation of a completed resident overnight run."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
import csv
from dataclasses import replace
from itertools import product
import json
from math import hypot
from multiprocessing import get_context
import os
from pathlib import Path
from random import Random

from learning.bedwars_mixed import ARMOR_CROSS, DISTANCE_BANDS, MixedJob, RTT_RANGES
from learning import resident_league_review as previous
from learning import sustained_overnight as overnight
from learning.nextgen_rollout import play_cohort
from physics.combat_rules import EXPERIMENTAL_HYPIXEL, VANILLA
from physics.scheduler import ArmSwing, Stage

SEED = 2_023_700_000
PROFILES = {"vanilla": VANILLA, "hypixel-experimental": EXPERIMENTAL_HYPIXEL}
SCRIPTS = ("Max", "Fixed", "P4", "FourRule", "Counterstep", "TunedSpacer",
           "HumanReentryLive", "HumanReentryTimed", "ReentryCycleEarly")
CAPS = (4, 6, 8, 10, 12, 15, 20, 30)
EVAL_OPPONENTS = ("adaptive-strong","blocker-strong","comboer-strong","evader-strong","tuned-strong")
MODES = ("sampled", "greedy")
COLUMNS = ("profile", "label", "rival", "mode", "cap")


def jsonl(path):
    with path.open() as source:
        return list(read_rows(source))


def read_rows(source):
    for line in source:
        yield json.loads(line)


def cuts(run):
    progress = jsonl(run/"progress.jsonl")
    end = progress[-1]
    if end["kind"] != "finished":
        raise ValueError("wait for a completed run with a final checkpoint")
    final = end["iteration"]
    archives = {int(p.stem.split("-")[1]): p for p in (run/"archive").glob("round-*.pt")}
    if final not in archives:
        raise ValueError("completed run is missing its final two-lineage bundle")
    target_cells = json.loads((run/"config.json").read_text())["evaluation_cells_per_profile"]
    summaries = defaultdict(list)
    for row in jsonl(run/"evaluation-summary.jsonl"):
        summaries[row["iteration"], row["profile"]].append(row)
    available = defaultdict(dict)
    for (i, profile), rows in summaries.items():
        keys = {(r["lineage"],r["cap"],r["sampled"],r["rival"]) for r in rows}
        if len(rows) == len(keys) == target_cells:
            available[i][profile] = rows
    result = {}
    for lineage in "AB":
        for j in (1, 2, 3):
            nearest = min(archives, key=lambda i:(abs(i-final*j/4), i))
            result[f"{lineage}-q{j}"] = nearest
        result[f"{lineage}-final"] = final
        working = {}
        for i, profiles in available.items():
            if i not in archives or not set(PROFILES) <= profiles.keys():
                continue
            rows = [r for p in PROFILES for r in profiles[p] if r["lineage"] == lineage]
            n = sum(r["wins"]+r["losses"]+r["timeouts"] for r in rows)
            if n:
                working[i] = sum(r["wins"]+.5*r["timeouts"] for r in rows)/n
        if working:
            result[f"{lineage}-working-best"] = max(working, key=working.get)
    return end, result


def export(run, output, selected, anchors):
    import torch
    from learning.sustained_resume import digest

    models = {label:str(anchors/f"{label}.pt") for label in ("A223","B223")}
    provenance = {label:dict(path=path,sha256=digest(Path(path))) for label,path in models.items()}
    for i in sorted(set(selected.values())):
        source = run/"archive"/f"round-{i:05d}.pt"
        bundle = torch.load(source, map_location="cpu", weights_only=True)
        if bundle["iteration"] != i or len(bundle["lineages"]) != 2:
            raise ValueError(f"bad two-lineage bundle: {source}")
        for label, iteration in selected.items():
            if i != iteration:
                continue
            state = bundle["lineages"]["AB".index(label[0])]
            path = output/f"{label}.pt"
            with path.open("xb") as target:
                torch.save({k:state[k] for k in ("schema","actor","ticks")},target)
            models[label] = str(path)
            provenance[label] = dict(path=str(path),sha256=digest(path),iteration=i,ticks=state["ticks"])
    (output/"models.json").write_text(json.dumps(models,indent=2)+"\n")
    (output/"provenance.json").write_text(json.dumps(provenance,indent=2)+"\n")
    return models


class ReviewGame(overnight.AuditGame):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.combo_side = None
        self.combo_length = 0
        self.last_hit_tick = -100
        self.last_blocked_incoming = -100

    def measure_frame(self, frame):
        old = self.pos
        super().measure_frame(frame)
        self.stats["horizontal_self_travel"] += hypot(self.pos[0][0]-old[0][0], self.pos[0][2]-old[0][2])
        self.stats["swings"] += sum(p.stage is Stage.GENERATED and p.packet.player == self.player
                                    and isinstance(p.packet.payload,ArmSwing) for p in frame.packets)
        for hit in frame.server.attacks:
            if not hit.damage.accepted:
                continue
            own = hit.intent.attacker == self.player
            if own and not hit.damage.base_knockback:
                self.stats["override_damage"] += hit.damage.applied_damage
            self.stats.update(trade_returns=own and self.combo_side is False and self.ticks-self.last_hit_tick <= 10,
                              blocked_then_hit=own and self.ticks-self.last_blocked_incoming <= 10)
            if not own and hit.damage.target.blocking:
                self.last_blocked_incoming = self.ticks
            elif own:
                self.last_blocked_incoming = -100
            if self.ticks-self.last_hit_tick > 20 or own != self.combo_side:
                if own and self.combo_side is False and self.combo_length >= 2 and self.ticks-self.last_hit_tick <= 20:
                    self.stats["incoming_combo_interruptions"] += 1
                self.combo_side, self.combo_length = own, 0
            self.combo_length += 1
            self.last_hit_tick = self.ticks
            if own and self.combo_length == 2:
                self.stats["own_combos"] += 1
            key = "longest_own_combo" if own else "longest_incoming_combo"
            self.stats[key] = max(self.stats[key], self.combo_length)

    def result(self):
        bout = super().result()
        bout.row["outcome"] = ("timeout" if self.outcome.reason.value == "timeout" else
                               "draw" if self.outcome.winner is None else
                               "win" if self.outcome.winner == self.player else "loss")
        return bout


def initialize(models, root, suite):
    os.chdir(root)
    overnight.initialize(models, suite)
    previous.forks.initialize(models)


def scenario_cell(i):
    # Replicate the same 48-cell equipment/distance/RTT cross before repeating.
    # Coprime stride spreads all three factors through even a short smoke panel.
    band, armor, rtt = tuple(product(DISTANCE_BANDS, ARMOR_CROSS, RTT_RANGES))[(i*19)%48]
    return band, armor, rtt


def fight(task):
    label, rival, mode, cap, profile, start, stop, *bank = task
    actor = overnight.actor_for(label, cap)
    other = overnight.actor_for(rival, cap) if rival in overnight.PATHS else None
    games = []
    for i in range(start,stop):
        seed = (bank[0] if bank else SEED)+i
        band, armor, rtt = scenario_cell(i)
        for seat in (0,1):
            custom = rival in ("TunedSpacer","HumanReentryTimed") or rival.startswith("bot:")
            job = MixedJob(seed,seat,"Passive" if custom else rival,"overnight-review",
                           band,armor,rtt,(25,60,100)[i%3],tick_limit=600)
            game = ReviewGame(job, actor, overnight.sustained_v2.FROZEN, other=other,
                              sampled=mode=="sampled", combat_rules=PROFILES[profile])
            if custom:
                rival_seed = Random(seed ^ 0xE645A43).getrandbits(64)
                if rival == "TunedSpacer":
                    game.rival = overnight.TunedSpacer(overnight.TUNING,rival_seed,yaw_cap=65).act
                elif rival == "HumanReentryTimed":
                    from learning.human_reentry import HumanReentryTimed
                    game.rival = HumanReentryTimed(rival_seed).act
                else:
                    import profiles
                    import tactics
                    game.rival = tactics.TacticalBot(profiles.resolve(rival[4:]),rival_seed).act
                game.job = replace(job,rival=rival)
            games.append(game)
    return [dict(label=label,mode=mode,cap=cap,profile=profile,cap_both=other is not None,**b.row)
            for b in play_cohort(games)]


def conditions(rows):
    groups = defaultdict(lambda: (Counter(),Counter()))
    for row in rows:
        key = tuple(row[k] for k in COLUMNS)
        for factor, value in (("all","all"), ("distance",row["band"]), ("armor",tuple(row["armor"])),
                              ("kit",tuple(tuple(kit) for kit in row["kit"])),
                              ("realized_rtt_40ms",tuple(int(r)//40 for r in row["rtt"]))):
            outcomes, stats = groups[(*key,factor,value)]
            outcomes[row["outcome"]] += 1
            stats.update(row["stats"])
            stats["server_ticks"] += row["ticks"]
    def ratio(a,b):
        return a/b if b else None

    for key, (outcomes, stats) in groups.items():
        n = outcomes.total()
        yield dict(zip((*COLUMNS,"condition","level"),key,strict=True), n=n,
                   wins=outcomes["win"], losses=outcomes["loss"], timeouts=outcomes["timeout"], draws=outcomes["draw"],
                   half_credit=(outcomes["win"]+.5*(outcomes["timeout"]+outcomes["draw"]))/n,
                   accepted_per_click=ratio(stats["accepted"],stats["taps"]),
                   damage_per_click=ratio(stats["damage_dealt"],stats["taps"]),
                   out_of_range_tap_share=ratio(stats["taps_far"],stats["taps"]),
                   gap_closure_share=ratio(stats["closing_flee"],stats["flee_ticks"]),
                   upward_far_share=ratio(stats["far_up"],stats["far"]),
                   far_click_share=ratio(stats["far_click"],stats["far"]),
                   far_sneak_share=ratio(stats["far_sneak"],stats["far"]),
                   far_block_input_share=ratio(stats["far_use"],stats["far"]), stats=dict(stats))


def learning_curves(run, output):
    counters = {(r["iteration"],r["lineage"]):r for r in jsonl(run/"progress.jsonl") if r["kind"] == "update"}
    with (output/"working-curves.csv").open("x") as out:
        writer = csv.writer(out)
        writer.writerow(("iteration","lineage","learner_decisions","cumulative_server_ticks","profile",
                         "cap","mode","rival","wins","losses","timeouts","half_credit"))
        for r in jsonl(run/"evaluation-summary.jsonl"):
            update = counters.get((r["iteration"],r["lineage"]),{})
            w,l,t = (r[k] for k in ("wins","losses","timeouts"))
            writer.writerow((r["iteration"],r["lineage"],update.get("cumulative_decisions",0),update.get("ticks"),
                             r["profile"],r["cap"],"sampled" if r["sampled"] else "greedy",r["rival"],w,l,t,
                             (w+.5*t)/(w+l+t)))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("run", type=Path)
    p.add_argument("anchors", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--suite", type=Path)
    p.add_argument("--independent", action="append", choices=EVAL_OPPONENTS, default=[])
    p.add_argument("--pairs", type=int, default=48)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--caps", type=int, nargs="+", choices=CAPS, default=[6,12,30])
    p.add_argument("--screen", action="store_true",
                   help="all checkpoints on matched core matchups, endpoints on the extended panel")
    p.add_argument("--confirm", nargs="+", metavar="LABEL",
                   help="confirm named candidates on a fresh, larger conditions panel")
    p.add_argument("--deep-direct", action="store_true",
                   help="run only named candidates versus both 223M references and each other")
    p.add_argument("--execute", action="store_true")
    a = p.parse_args()
    if min(a.pairs,a.workers)<1 or (a.independent and a.suite is None):
        p.error("positive evaluation bounds and a suite directory for independent profiles are required")
    if a.deep_direct and not a.confirm:
        p.error("--deep-direct requires --confirm")
    if a.confirm and not a.deep_direct and a.suite is None:
        p.error("the confirmation panel requires --suite for the independent adaptive opponent")
    try:
        end, selected = cuts(a.run)
    except ValueError as exc:
        p.error(str(exc))
    if a.confirm and any(label not in selected for label in a.confirm):
        p.error("confirmation labels must be exported cuts")
    plan = dict(completion=end, cut_iterations=selected, profiles=tuple(PROFILES), pairs=a.pairs,
                caps=a.caps, modes=MODES, fresh_seed=SEED+(200_000 if a.deep_direct else 100_000 if a.confirm else 0),
                independent=a.independent, screen=a.screen, confirm=a.confirm, deep_direct=a.deep_direct)
    print(json.dumps(plan,indent=2))
    if not a.execute:
        return
    a.output.mkdir()
    models = export(a.run.resolve(),a.output.resolve(),selected,a.anchors.resolve())
    learning_curves(a.run,a.output)
    endpoints = tuple(k for k in models if k.endswith(("final","working-best")))
    panels = [(l,r) for l in models for r in (*SCRIPTS, *(f"bot:{n}" for n in a.independent), "A223","B223","B-73907","FrozenV3","FrozenV4","FrozenApproach")
              if l != r]
    panels += [(l,r) for l,r in product((*endpoints,"A223","B223"), endpoints) if l != r]
    if a.confirm:
        candidates = tuple(a.confirm)
        actors = (*candidates,"A223","B223")
        cells = [(l,r,m,c,p) for l,r,m,c,p in product(
            actors, ("A223","B223","HumanReentryTimed","ReentryCycleEarly","bot:adaptive-strong"),
            MODES,a.caps,PROFILES) if l!=r and (m=="sampled" or c in (6,12,30))]
        # Include both perspectives for each confirmed direct matchup.
        cells += [(l,r,m,12,p) for l,r,m,p in product(candidates,candidates,MODES,PROFILES) if l!=r]
        if a.deep_direct:
            cells = [(l,r,"sampled",c,p) for l,r,c,p in product(actors,actors,a.caps,PROFILES) if l!=r]
    elif a.screen:
        core = ("A223","B223","HumanReentryTimed","Max","bot:adaptive-strong")
        anchors = (*endpoints,"A223","B223")
        cells = [(l,r,m,c,p) for (l,r),m,c,p in product(panels,MODES,a.caps,PROFILES)
                 if ((r in core and (m == "sampled" or c in (6,12,30)))
                     or (l in anchors and c in (6,12,30)))]
    else:
        cells = [(l,r,m,c,p) for (l,r),m,c,p in product(panels,MODES,a.caps,PROFILES)]
    tasks = [(l,r,m,c,p,start,min(start+8,n),plan["fresh_seed"])
             for l,r,m,c,p in cells
             for n in (max(a.pairs,24) if a.confirm and c == 12 and r in models else a.pairs,)
             for start in range(0,n,8)]
    plan["duels"] = sum(2*(task[6]-task[5]) for task in tasks)
    root = a.run.resolve().parent.parent
    suite = "" if a.suite is None else str(a.suite.resolve())
    (a.output/"plan.json").write_text(json.dumps(plan,indent=2)+"\n")
    with ProcessPoolExecutor(a.workers,mp_context=get_context("spawn"),initializer=initialize,
                             initargs=(models,root,suite)) as pool:
        with (a.output/"duels.jsonl").open("x",buffering=1) as out:
            for result in pool.map(fight,tasks,chunksize=1):
                for row in result:
                    print(json.dumps(row),file=out)
        chase_pairs = 0 if a.deep_direct else min(a.pairs,16)
        chase_bank = tuple(product(range(plan["fresh_seed"]+10_000,plan["fresh_seed"]+10_000+chase_pairs), (0,1),
                                   (*previous.STYLES,"sprint")))
        with (a.output/"pursuit.jsonl").open("x",buffering=1) as out:
            pursuit_tasks = [(l,m,c,*job) for l,m,c in (
                ("direct","scripted",30), *product((*a.confirm,"A223","B223") if a.confirm else models,MODES,
                                            (6,30) if (a.screen or a.confirm) else a.caps)) for job in chase_bank]
            for row in pool.map(previous.chase,pursuit_tasks,chunksize=8):
                print(json.dumps(row),file=out)
    with (a.output/"conditions.jsonl").open("x") as out, (a.output/"duels.jsonl").open() as source:
        for row in conditions(read_rows(source)):
            print(json.dumps(row),file=out)


if __name__ == "__main__":
    main()
