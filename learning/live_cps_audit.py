"""Matched offline cadence and re-entry evaluation. Uses no promotion scenarios."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from itertools import product
import json
from multiprocessing import get_context
from pathlib import Path
from random import Random

from learning import sustained_overnight as audit
from learning import sustained_v2
from learning.combat_space import CURRENT_FIELDS, decode
from learning.bedwars_train import FEATURES
from learning.human_reentry import TunedSpacer
from learning.nextgen_rollout import play_cohort
from physics.duel import EndReason
from physics.fixed_rule import has_pick

CAPS = (4, 6, 8, 10, 12, 15, 20, 30)
RIVALS = ("Max", "Fixed", "TunedSpacer", "HumanReentryLive", "FourRule", "bot:tuned-strong")
CAP_FEATURE = FEATURES + CURRENT_FIELDS.index("click_budget_limit")
SEED = 1_272_430_500


class CadenceGame(audit.AuditGame):
    def __init__(self, *args, intervention, **kwargs):
        super().__init__(*args, **kwargs)
        self.intervention = intervention
        self.previous_attack = self.previous_hit = None

    def advance(self, profile=None):
        request = super().advance(profile)
        if request and self.intervention == "label-30":
            player, obs, client, features = request
            # The true remaining budget, refill and mask still reflect the active cap.
            features = (*features[:CAP_FEATURE], 30., *features[CAP_FEATURE + 1:])
            return player, obs, client, features
        return request

    def submit(self, player, obs, client, values, choices, lp):
        if self.intervention == "pick-filter" and choices[6]:
            action = decode(client.modern.spec, obs, choices)
            if not has_pick(obs, action.yaw, action.pitch):
                choices = (*choices[:6], 0, *choices[7:])
                self.stats["vetoed"] += action.attack_presses
        super().submit(player, obs, client, values, choices, lp)

    def measure_frame(self, frame):
        super().measure_frame(frame)
        for hit in frame.server.attacks:
            if hit.intent.attacker != self.player:
                continue
            if self.previous_attack is not None:
                delay = self.ticks - self.previous_attack
                self.stats.update(attack_gap_n=1, attack_gap_ticks=delay, same_tick_attacks=delay == 0)
            self.previous_attack = self.ticks
            if hit.damage.accepted:
                if self.previous_hit is not None:
                    delay = self.ticks - self.previous_hit
                    self.stats.update(hit_gap_n=1, hit_gap_ticks=delay, accepted_within_two_ticks=delay <= 2)
                self.previous_hit = self.ticks

    def result(self):
        bout = super().result()
        bout.row["outcome"] = ("win" if bout.row["win"] else "loss" if self.outcome.winner is not None
                               else "timeout" if self.outcome.reason is EndReason.TIMEOUT else "draw")
        return bout


def play(task):
    model, mode, cap, rival, seed, count, intervention, fixed_rtt = task
    actor = audit.actor_for(model, cap)
    custom = rival in ("TunedSpacer", "HumanReentryTimed") or rival.startswith("bot:")
    games = []
    for job in audit.bank(seed, count, rival):
        if fixed_rtt:
            delays = tuple((rtt, rtt) for rtt in fixed_rtt)
            job = replace(job, rtt=delays[::-1] if job.side else delays)
        game = CadenceGame(replace(job, rival="Passive") if custom else job,
                           actor, sustained_v2.FROZEN, sampled=mode == "sampled", intervention=intervention)
        if custom:
            rng = Random(job.seed)
            for _ in range(3):
                rng.getrandbits(64)
            rival_seed = [rng.getrandbits(48) for _ in range(2)][1-job.side]
            if rival == "TunedSpacer":
                controller = TunedSpacer(audit.TUNING, rival_seed, yaw_cap=65)
            elif rival == "HumanReentryTimed":
                from learning.human_reentry import HumanReentryTimed
                controller = HumanReentryTimed(rival_seed)
            else:
                import profiles
                import tactics
                controller = tactics.TacticalBot(profiles.resolve(rival[4:]), rival_seed)
            game.rival = controller.act
            game.job = job
        games.append(game)
    return [dict(model=model, mode=mode, cap=cap, intervention=intervention,
                 matched_rtt=fixed_rtt, **bout.row) for bout in play_cohort(games)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("original", type=Path)
    parser.add_argument("suite", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--scenes", type=int, default=8, choices=range(1, 13))
    parser.add_argument("--panel", choices=("cadence", "reentry"), default="cadence")
    args = parser.parse_args()
    models = audit.positions(args.run, args.original)
    modes = ("greedy", "sampled")
    final = ("A162", "B162")
    if args.panel == "cadence":
        comparison = list(product(final, modes, CAPS, RIVALS))
        comparison.extend(product(("A40", "B40"), modes, (30,), RIVALS))
        tasks = [(*setting, SEED, args.scenes, "normal", None) for setting in comparison]
        tasks.extend((*setting, SEED, args.scenes, intervention, None)
                     for *setting, intervention in product(final, modes, (6, 30),
                         ("Max", "Fixed", "HumanReentryLive"), ("label-30", "pick-filter"))
                     if intervention != "label-30" or setting[2] < 30)
    else:
        tasks = [(model, mode, 30, rival, SEED + 8000, args.scenes, "normal", link)
                 for model, mode, rival, link in product(final, modes,
                     ("HumanReentryLive", "HumanReentryTimed"), ((0, 0), (40, 40), (80, 40), (40, 120)))]
    with (args.output.open("x") as stream,
          ProcessPoolExecutor(args.workers, mp_context=get_context("spawn"),
                              initializer=audit.initialize, initargs=(models, args.suite.resolve())) as pool):
        for result in pool.map(play, tasks):
            for row in result:
                print(json.dumps(row, separators=(",", ":")), file=stream)
            stream.flush()


if __name__ == "__main__":
    main()
