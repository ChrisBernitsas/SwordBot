"""Replay recorded human inputs from a common state against old and new V2 actors."""

import argparse
from bisect import bisect_right
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
import json
from math import hypot
from multiprocessing import get_context
from pathlib import Path

import torch

from learning.combat_space import CombatSpec
from learning.nextgen_pilot import state_bytes
from learning.nextgen_rollout import DecisionClient, sample_actions
from learning.reentry_replay import ANCHOR, WINDOW, setup, tracked_actions
from learning.sustained_v2 import hydrate
from physics.damage import Weapon
from physics.duel import Duel, DuelConfig, TargetingYaw
from physics.equipment import Armor, ArmorMaterial
from physics.scheduler import DuelScheduler
from physics.timing import LinkTiming, MS_NS, TickClock


def excerpts(capture, managed=None):
    iron_wood = Armor(ArmorMaterial.LEATHER, ArmorMaterial.LEATHER, ArmorMaterial.IRON, ArmorMaterial.IRON)
    with capture.open() as source:
        for line in source:
            round_data = json.loads(line)
            if managed is not None and round_data["result"] == "aborted":
                continue
            conditions = managed[round_data["round"]] if managed is not None else None
            if conditions and any((kit["armor_points"], kit["weapon_id"]) != (11, 268)
                                  for kit in conditions["kits"].values()):
                raise ValueError("managed short-fork comparison expects the recorded iron/wood kit")
            humans, bots = round_data["human"], round_data["bot"]
            times = [[sample["ms"] for sample in player] for player in (humans, bots)]
            for phase in round_data["phases"]:
                if not (phase["evidence"] == "turn_and_run" and phase["peak_gap"] > 5 and phase["reclosed"]):
                    continue
                anchor = phase["peak_ms"] - ANCHOR
                frame = next((f for f in reversed(round_data["server"]) if f["ms"] <= anchor), None)
                indices = [bisect_right(ts, anchor)-1 for ts in times]
                if frame is None or min(indices) < 0 or min(frame[k]["health"] for k in ("human", "bot")) <= 0:
                    continue
                h, b = indices
                seconds = min(anchor + WINDOW * 50, phase["end_contact_ms"])
                ticks = max(1, (seconds-anchor)//50)
                hits = [x for x in round_data["attacks"] if anchor < x["ms"] < anchor+ticks*50
                        and x["kind"] in ("fresh", "override")]
                margin = sum(x["hp_delta"] * (1 if x["actor"] == "human" else -1) for x in hits)
                setups = (setup(humans[h], frame["human"]), setup(bots[b], frame["bot"]))
                if conditions:
                    setups = tuple(replace(s, weapon=Weapon.WOOD_SWORD, armor=iron_wood,
                                           damage=replace(s.damage, armor_points=iron_wood.points)) for s in setups)
                yield dict(round=round_data["round"], phase=phase["number"], anchor=anchor, ticks=ticks,
                           actor=round_data["opponent"], human_margin=margin,
                           human_first=hits[0]["actor"] if hits else None,
                           human=humans[h:h+ticks+3],
                           events=[x for x in round_data["human_events"] if x["type"] == "input"
                                   and humans[h]["tick"] <= x["tick"] <= humans[h]["tick"]+ticks+2],
                           setups=setups, latency=conditions["latency_ms"] if conditions else None,
                           offsets=tuple(max(0, min(49, s["ms"] + 50-anchor)) * MS_NS
                                         for s in (humans[h], bots[b])))


def initialize(models):
    torch.set_num_threads(1)
    global ACTORS
    ACTORS = {}
    for name, path in models.items():
        saved = torch.load(path, weights_only=True, map_location="cpu")
        ACTORS[name] = hydrate(state_bytes(saved["actor"]), CombatSpec.from_manifest(saved["schema"]))


@torch.no_grad()
def forks(row):
    seed = 980_200_000 + row["round"]*100 + row["phase"]
    original = "live-A" if row["actor"].startswith("v2a") else "B40"
    captured_mode = row["actor"].rsplit("-", 1)[1]
    both_modes = [(model, mode) for model in ("A162", "B162") for mode in ("sampled", "greedy")]
    human = tracked_actions(row["human"], row["events"], 0, False)
    results = []
    for model, mode in ((original, captured_mode), *both_modes):
        actor = ACTORS[model]
        bot = DecisionClient(actor, seed)
        duel = Duel(*row["setups"], seed=seed,
                    config=DuelConfig(max_ticks=row["ticks"], targeting_yaw=TargetingYaw.BODY))
        delay = 0 if row["round"] <= 6 else 20 * MS_NS
        links = ((LinkTiming(delay, delay),)*2 if row["latency"] is None else
                 tuple(LinkTiming(*(round(ms * MS_NS) for ms in row["latency"][role])) for role in ("human", "bot")))
        scheduler = DuelScheduler(duel, client_clocks=tuple(TickClock(p) for p in row["offsets"]),
                                  links=links, timing_seed=seed, client_feedback=True)

        def act(player, tick, observation):
            if player == 0:
                return human(tick, observation)
            values = bot.encode(observation, scheduler.feedback(player))
            choices, _ = sample_actions(actor, torch.tensor([values]), [bot], mode == "sampled")
            return bot.action(observation, tuple(choices[0].tolist()))

        damage = [0., 0.]
        first = None
        first_crit = False
        min_gap = float("inf")
        while duel.outcome is None:
            frame = scheduler.step_observed(act)
            a, b = (player.feet for player in duel.server)
            min_gap = min(min_gap, hypot(a[0]-b[0], a[2]-b[2]))
            for hit in frame.server.attacks:
                if hit.damage.accepted:
                    player = hit.intent.attacker
                    damage[player] += hit.damage.applied_damage
                    if first is None:
                        first, first_crit = player, hit.damage.critical_eligible
        results.append(dict(round=row["round"], phase=row["phase"], actor=row["actor"], model=model, mode=mode,
                            observed_margin=row["human_margin"], observed_first=row["human_first"],
                            first=first, first_crit=first_crit, damage=damage, min_gap=min_gap))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("capture", "manifest", "live_a", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--managed-server", type=Path, help="use recorded per-round proxy delays and iron/wood kit")
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text())
    models = {k: manifest[k]["path"] for k in ("A162", "B162", "B40")}
    models["live-A"] = args.live_a
    managed = None
    if args.managed_server:
        from diagnostics.live_session_review import metadata
        managed = metadata(args.managed_server)
    with args.output.open("x") as target, ProcessPoolExecutor(
            args.workers, mp_context=get_context("spawn"), initializer=initialize,
            initargs=(models,)) as pool:
        for rows in pool.map(forks, excerpts(args.capture, managed), chunksize=4):
            target.writelines(json.dumps(row) + "\n" for row in rows)
            target.flush()


if __name__ == "__main__":
    main()
