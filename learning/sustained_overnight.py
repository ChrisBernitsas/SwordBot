"""Fresh offline evaluation of sustained V2 checkpoints. Uses no promotion data."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import lru_cache
from hashlib import sha256
from itertools import combinations, product
import json
from math import hypot
from multiprocessing import get_context
from pathlib import Path
from random import Random
import sys

import torch

from learning import sustained_v2
from learning.bedwars_rollout import Historical
from learning.bedwars_mixed import ARMOR_CROSS, DISTANCE_BANDS, MixedJob, RTT_RANGES
from learning.combat_space import CombatSpec
from learning.curriculum_env import bearing
from learning.human_reentry import TunedSpacer
from learning.nextgen_rollout import Actor, Game, play_cohort
from physics.duel import AttackIntent, VelocityUpdate
from physics.scheduler import SprintAction, Stage

SCRIPTS = ("Hard", "Max", "Fixed", "Counterstep", "AirReentry", "HeldoutRetreat", "P4",
           "TunedSpacer", "HumanReentry", "HumanReentryLive", "FourRule")
CAP_RIVALS = ("Max", "Fixed", "TunedSpacer", "HumanReentryLive", "FourRule", "bot:tuned-strong")
REFERENCE = ("B-73907", "FrozenV3", "FrozenV4", "FrozenApproach")
SEED = 974_621_000
SPEC = CombatSpec(3, 30, 10)


def positions(run, original):
    paths = {}
    terminal = None
    with (run / "progress.jsonl").open() as stream:
        for line in stream:
            row = json.loads(line)
            if row["kind"] == "finished":
                terminal = row
    if not terminal or terminal["reason"] != "time":
        raise ValueError("Expected a completed time-limited run")
    for letter, seed in zip("AB", (164113, 168307), strict=True):
        prefix = f"v2-{seed}-"
        for million, folder in ((40, original), (80, run), (120, run)):
            paths[f"{letter}{million}"] = min(folder.glob(prefix + "*.pt"),
                key=lambda p: abs(int(p.stem.rsplit("-", 1)[1]) - million * 1_000_000))
        final = terminal["ticks_by_lineage"][f"v2-{seed}"]
        paths[f"{letter}162"] = run / f"{prefix}{final:09}.pt"
    return paths


def bank(start, count, rival):
    cells = list(product(DISTANCE_BANDS, ARMOR_CROSS))
    Random(start).shuffle(cells)
    return [MixedJob(start+i, seat, rival, "overnight", band, armor,
                     RTT_RANGES[(i + i//4) % 4], (25, 60, 100)[i % 3],
                     hp=((20., 20.), (20., 20.)), tick_limit=600)
            for i, (band, armor) in enumerate(cells[:count]) for seat in (0, 1)]


class AuditGame(Game):
    def __init__(self, job, learner, frozen, **options):
        super().__init__(job, learner, frozen, swap_roles=bool(job.side), **options)
        self.previous_look = None
        self.previous_jump_tick = -1
        self.primary = None
        self.latest_sprint = None
        self.velocity_opportunity = None
        self.now_fleeing = False
        self.excursion = None

    def advance(self, profile=None):
        request = super().advance(profile)
        while request and self.primary is not None:
            player, obs, _, _ = request
            if player != self.player:
                break
            action = self.primary.act(obs)
            self.measure_action(obs, action)
            self.pending_action = action
            request = super().advance(profile)
        return request

    def measure_action(self, obs, action):
        if action.yaw is None or action.pitch is None:
            action = replace(action, yaw=obs.own.yaw if action.yaw is None else action.yaw,
                             pitch=obs.own.pitch if action.pitch is None else action.pitch)
        super().measure_action(obs, action)
        _, _, _, gap, yaw_error, pitch_error = bearing(obs)
        yaw = action.yaw if action.yaw is not None else obs.own.yaw
        pitch = action.pitch if action.pitch is not None else obs.own.pitch
        yaw_error = (yaw_error - (yaw - obs.own.yaw) + 180) % 360 - 180
        pitch_error -= pitch - obs.own.pitch
        keys = action.movement
        turn = (yaw - obs.own.yaw + 180) % 360 - 180
        flip = self.previous_look is not None and turn * self.previous_look < -100
        self.previous_look = turn
        self.stats.update(aim_yaw_abs=abs(yaw_error), aim_pitch_abs=abs(pitch_error),
                          rapid_yaw_reversal=flip, far_up=gap >= 6 and pitch <= -20,
                          far_click=gap >= 6 and action.attack_presses > 0,
                          far_sneak=gap >= 6 and keys.sneak,
                          far_use=gap >= 6 and bool(action.right_click and action.right_click.held),
                          look_away=gap > 3 and abs(yaw_error) > 120 and keys.forward,
                          back_close=gap < 3.5 and keys.back,
                          far_ground=gap >= 6 and obs.own.movement.on_ground,
                          far_jump=gap >= 6 and keys.jump and obs.own.movement.on_ground,
                          pursuit_ground=self.now_fleeing and obs.own.movement.on_ground,
                          pursuit_jump=self.now_fleeing and obs.own.movement.on_ground and keys.jump,
                          burst=action.attack_presses > 1)

    def measure_frame(self, frame):
        old_pos = self.pos
        super().measure_frame(frame)
        dx, dz = old_pos[0][0]-old_pos[1][0], old_pos[0][2]-old_pos[1][2]
        gap = hypot(dx, dz)
        if gap:
            delta = self.pos[1][0]-old_pos[1][0], self.pos[1][2]-old_pos[1][2]
            self.now_fleeing = gap >= 4 and (dx*delta[0] + dz*delta[1])/gap < -.05
        current_gap = hypot(self.pos[0][0]-self.pos[1][0], self.pos[0][2]-self.pos[1][2])
        if self.job.rival in ("HumanReentryLive", "HumanReentryTimed"):
            controller_exiting = self.rival.__self__.phase == "exit"
            if controller_exiting and self.excursion is None:
                self.excursion = dict(peak=current_gap, returned=False, own=0., other=0., first=None)
            if self.excursion is not None:
                self.excursion["peak"] = max(self.excursion["peak"], current_gap)
                if self.excursion["returned"] and controller_exiting:
                    self.close_excursion()
                    self.excursion = dict(peak=current_gap, returned=False, own=0., other=0., first=None)
                self.excursion["returned"] |= not controller_exiting
        for hit in frame.server.attacks:
            own = hit.intent.attacker == self.player
            if own:
                self.stats.update(admitted=hit.admitted, rejected=hit.admitted and not hit.damage.accepted)
            if not hit.damage.accepted:
                continue
            self.stats.update(blocked_outgoing=own and hit.damage.target.blocking,
                              blocked_incoming=not own and hit.damage.target.blocking,
                              incoming_hits=not own)
            if self.excursion is not None:
                side = "own" if own else "other"
                self.excursion[side] += hit.damage.applied_damage
                if self.excursion["first"] is None and self.excursion["returned"]:
                    self.excursion["first"] = side
                    self.excursion["first_crit"] = hit.damage.critical_eligible

        # Packet/tick timing only. Proximity to knockback is a candidate reset.
        timeline = [(p.time_ns, 0, p) for p in frame.packets if p.packet.player == self.player]
        timeline.extend((c.time_ns, 1, c) for c in frame.clients if c.player == self.player)
        for when, kind, event in sorted(timeline, key=lambda row: row[:2]):
            if kind == 0:
                payload = event.packet.payload
                if event.stage is Stage.APPLIED and isinstance(payload, VelocityUpdate):
                    self.velocity_opportunity = when
                elif event.stage is Stage.GENERATED and isinstance(payload, SprintAction):
                    if payload.active and self.latest_sprint is not None and when-self.latest_sprint <= 200_000_000:
                        self.stats["sprint_off_on_200ms"] += 1
                    self.latest_sprint = None if payload.active else when
                elif event.stage is Stage.GENERATED and isinstance(payload, AttackIntent):
                    self.stats["generated_attacks"] += 1
            else:
                movement = event.state.movement
                takeoff = movement.jump_ticks == 10 and event.tick != self.previous_jump_tick
                if takeoff:
                    self.previous_jump_tick = event.tick
                    self.stats.update(far_sprint_takeoff=gap >= 6 and movement.sprinting,
                                      fleeing_sprint_takeoff=self.now_fleeing and movement.sprinting)
                if self.velocity_opportunity is not None and when >= self.velocity_opportunity:
                    self.stats.update(velocity_opps=1, takeoff_next_velocity_tick=takeoff)
                    self.velocity_opportunity = None

    def close_excursion(self):
        excursion = self.excursion
        if excursion["peak"] > 5 and excursion["returned"]:
            first = excursion["first"]
            self.stats.update(wide_excursions=1, won_reentry=first == "own",
                              lost_reentry=first == "other",
                              lost_critical_reentry=first == "other" and excursion["first_crit"],
                              reentry_damage_margin=excursion["own"]-excursion["other"])
        self.excursion = None

    def result(self):
        if self.excursion is not None:
            self.close_excursion()
        return super().result()


def initialize(paths, suite):
    torch.set_num_threads(1)
    global PATHS, TUNING, SNAPSHOTS
    SNAPSHOTS = sustained_v2.references()
    sustained_v2.initialize(SPEC, SNAPSHOTS)
    PATHS = paths
    TUNING = json.loads(Path(__file__).with_name("reentry_tuned.json").read_text())
    sys.path.insert(0, str(suite))


@lru_cache
def actor_for(label, cap):
    if label in REFERENCE:
        return Actor("A", SNAPSHOTS["B-73907"]).eval()
    saved = torch.load(PATHS[label], map_location="cpu", weights_only=True)
    if saved["schema"] != SPEC.manifest():
        raise ValueError(f"Unexpected actor schema at {PATHS[label]}")
    actor = Actor("D", None, spec=replace(SPEC, clicks_per_second=cap), allow_multi_tap=True)
    actor.load_state_dict(saved["actor"])
    return actor.eval()


def play(task):
    label, rival, mode, cap, start, count, *link = task
    actor = actor_for(label, cap)
    other = actor_for(rival, 30) if rival in PATHS else None
    custom = rival == "TunedSpacer" or rival.startswith("bot:")
    games = []
    for job in bank(start, count, rival):
        if link:
            (own_rtt, other_rtt), = link
            role_delays = ((own_rtt, own_rtt), (other_rtt, other_rtt))
            job = replace(job, rtt=role_delays[::-1] if job.side else role_delays)
        game = AuditGame(replace(job, rival="Passive") if custom else job,
                         actor, sustained_v2.FROZEN, other=other, sampled=mode == "sampled")
        if custom or label in REFERENCE:
            # Match Game's per-seat action streams without drawing from the scheduler.
            rng = Random(job.seed)
            for _ in range(3):
                rng.getrandbits(64)
            seeds = tuple(rng.getrandbits(48) for _ in (0, 1))
            if label in REFERENCE:
                game.primary = Historical(sustained_v2.FROZEN[label], seeds[job.side],
                                          sampled=mode == "sampled")
        if custom:
            seed = seeds[1-job.side]
            if rival == "TunedSpacer":
                game.rival = TunedSpacer(TUNING, seed, yaw_cap=65).act
            else:
                import profiles
                import tactics
                game.rival = tactics.TacticalBot(profiles.resolve(rival[4:]), seed).act
            game.job = job
        games.append(game)
    bank_name = "latency" if link else "main" if start == SEED else "cps"
    return [dict(label=label, mode=mode, cap=cap, bank=bank_name, **bout.row)
            for bout in play_cohort(games)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("run", "original", "suite", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--challenger", action="append", default=[], metavar="LABEL=CHECKPOINT",
                        help="evaluate additional checkpoints on a fixed subset of the main bank")
    parser.add_argument("--latency-audit", action="store_true",
                        help="rerun identical scenes under four exact transport RTT pairs")
    args = parser.parse_args()
    if args.latency_audit and args.challenger:
        parser.error("choose a latency audit or a challenger panel")

    paths = positions(args.run, args.original)
    challengers = {}
    for definition in args.challenger:
        label, separator, path = definition.partition("=")
        if not separator or not label or label in paths or label in REFERENCE or label in challengers:
            parser.error("--challenger requires a unique LABEL=CHECKPOINT")
        challengers[label] = Path(path)
    paths.update(challengers)
    args.output.mkdir()
    manifest = {k: {"path": str(v.resolve()), "sha256": sha256(v.read_bytes()).hexdigest()}
                for k, v in paths.items()}
    (args.output / "models.json").write_text(json.dumps(manifest, indent=2) + "\n")
    sys.path.insert(0, str(args.suite.resolve()))
    from suite import GROUPS

    claude = [rival for group in GROUPS.values() for rival in group if rival.startswith("bot:")]
    cross = (*paths, *REFERENCE)
    modes = ("sampled", "greedy")
    if args.latency_audit:
        tasks = [(label, rival, mode, 30, SEED + 100_000, 8, link)
                 for label, rival, mode, link in product(("A40", "B40", "A162", "B162"),
                     ("B-73907", "HumanReentryLive", "TunedSpacer", "FourRule"), modes,
                     ((0, 0), (40, 40), (0, 100), (100, 0)))]
    elif challengers:
        probe = (*SCRIPTS, "bot:tuned-strong", "bot:spacer-strong", "bot:blocker-strong",
                 "bot:evader-strong", "bot:tuned-expert", "bot:unseen-strong-101",
                 "bot:unseen-expert-201")
        tasks = [(label, rival, mode, 30, SEED, 12) for label, rival, mode in product(
            challengers, (*probe, "A162", "B120", "B162", *REFERENCE), modes)]
        tasks += [(a, b, mode, 30, SEED, 12)
                  for (a, b), mode in product(combinations(challengers, 2), modes)]
    else:
        tasks = [(label, rival, mode, 30, SEED, 12)
                 for (label, rival), mode in product(combinations(cross, 2), modes)]
        tasks += [(label, rival, mode, 30, SEED, 12)
                  for label, rival, mode in product((*paths, "B-73907"), (*SCRIPTS, *claude), modes)]
        tasks += [(label, rival, mode, cap, SEED + 100_000, 8)
                  for label, rival, mode, cap in product(("A40", "B40", "A162", "B162"), CAP_RIVALS, modes,
                                                         (12, 20, 30))]
    with (args.output / "fights.jsonl").open("x") as output, ProcessPoolExecutor(
            args.workers, mp_context=get_context("spawn"), initializer=initialize,
            initargs=(paths, args.suite.resolve())) as pool:
        for sequence, rows in enumerate(pool.map(play, tasks, chunksize=1), 1):
            output.writelines(json.dumps(row) + "\n" for row in rows)
            output.flush()
            if sequence % 25 == 0 or sequence == len(tasks):
                print(f"{sequence}/{len(tasks)} cohorts", flush=True)


if __name__ == "__main__":
    main()
