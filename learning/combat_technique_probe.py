"""Bounded offline action interventions against fixed opponents on fresh mirrored seeds."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from itertools import product
import json
from math import atan2, degrees
from multiprocessing import get_context
from pathlib import Path
from random import Random

from learning import sustained_overnight as audit
from learning.bedwars_mixed import ARMOR_CROSS, MixedJob
from learning.combat_space import PITCH_COUNTS, YAW_COUNTS, decode
from learning.curriculum_env import bearing
from learning.nextgen_rollout import play_cohort
from learning.reentry_cycle import CYCLE_PRESETS, ReentryCycle
from physics.combat_rules import REPORTED_HYPOTHESIS, VANILLA
from physics.fixed_rule import has_pick
from physics.timing import LinkTiming, MS_NS
from physics.scheduler import OwnSprintFlag, OwnSprintSpeed, Stage

SEED = 2_012_280_000
INDEPENDENT_SEED = 2_016_870_000
CYCLE_CANDIDATES = {
    "guarded-cycle": replace(CYCLE_PRESETS["ReentryCycleEarly"], block="both", block_at=3.15),
    "long-backstep-cycle": replace(CYCLE_PRESETS["ReentryCycleEarly"], turn_delay=8, block_at=3.5),
}
RULES = {"base": VANILLA, "momentum": replace(VANILLA, horizontal_divisor=1.),
         "reported": REPORTED_HYPOTHESIS}


class ProbeGame(audit.AuditGame):
    def __init__(self, *args, intervention, **kwargs):
        super().__init__(*args, **kwargs)
        self.intervention = intervention
        self.velocity_pending = False
        self.previous_remote = self.last_probe_velocity = None
        if intervention == "ignore-own-sprint-sync":
            apply = self.scheduler._apply_inbound

            def ignore_sprint_packets(player, now):
                inbox = self.scheduler._client_inboxes[player]
                retained = [pair for pair in inbox if not isinstance(pair[1].payload, (OwnSprintFlag, OwnSprintSpeed))]
                inbox.clear()
                inbox.extend(retained)
                apply(player, now)

            self.scheduler._apply_inbound = ignore_sprint_packets
        if intervention == "keep-local-motion":
            duel = self.scheduler.duel
            predict = duel._predict_client_attack

            def sprint_clear_only(player):
                before = duel.clients[player].movement
                predict(player)
                if player == self.player and before.sprinting:
                    current = duel.clients[player]
                    duel._clients[player] = replace(current, movement=replace(current.movement, velocity=before.velocity))

            duel._predict_client_attack = sprint_clear_only

    def submit(self, player, obs, client, values, choices, lp):
        if player == self.player:
            _, _, _, gap, _, _ = bearing(obs)
            original = tuple(choices)
            choices = list(choices)
            mode = self.intervention
            if mode in ("intercept", "deny-entry", "guard-entry"):
                self.counter_reentry(obs, choices, mode)
            if mode == "pick-only" and choices[6]:
                action = decode(client.actor.spec, obs, choices)
                if not has_pick(obs, action.yaw, action.pitch):
                    choices[6] = 0
            if mode == "one-press":
                choices[6] = min(1, choices[6])
            if mode == "quiet-far" and gap >= 6:
                choices[6:9] = (0, 0, 0)
            if mode == "no-jump" or (mode == "no-velocity-jump" and self.velocity_pending):
                choices[4] = 0
            if mode in ("straight", "alternate", "circle", "counter"):
                choices[3] = 0
                if 1.5 <= gap <= 4.5:
                    sign = self.job.seed % 2
                    if mode == "alternate":
                        choices[3] = 1 + (sign + self.stats["decisions"] // 7) % 2
                    elif mode == "circle":
                        choices[3] = 1 + sign
                    elif mode == "counter":
                        previous = self.previous_remote
                        remote = obs.opponent.feet
                        if previous is not None:
                            # Project delayed opponent motion on our line-of-centers tangent.
                            dx, _, dz, _, _, _ = bearing(obs)
                            lateral = dz * (remote[0] - previous[0]) - dx * (remote[2] - previous[2])
                            if abs(lateral) > .015:
                                choices[3] = 1 if lateral > 0 else 2
                self.previous_remote = obs.opponent.feet
            self.stats.update(action_intervened=tuple(choices) != original)
            self.velocity_pending = False
        super().submit(player, obs, client, values, tuple(choices), lp)

    def counter_reentry(self, obs, choices, mode):
        dx, _, dz, gap, yaw, pitch = bearing(obs)
        remote = obs.opponent.feet
        previous, self.previous_remote = self.previous_remote, remote
        if previous is None or gap <= 0:
            return
        vx, vy, vz = (x-y for x, y in zip(remote, previous, strict=True))
        radial = (dx*vx + dz*vz)/gap

        if mode == "intercept" and gap > 3.6 and radial > .025:
            lead_x, lead_z = dx + 2*vx, dz + 2*vz
            yaw = (degrees(atan2(-lead_x, lead_z)) - obs.own.yaw + 180) % 360 - 180
            choices[0] = min(range(len(YAW_COUNTS)), key=lambda i: abs(.15*YAW_COUNTS[i] - yaw))
            choices[1] = min(range(len(PITCH_COUNTS)), key=lambda i: abs(.15*PITCH_COUNTS[i] - pitch))
            choices[2:6] = (int(abs(yaw) < 60), 0, int(gap > 4.6 and abs(yaw) < 35), int(abs(yaw) < 60))
            choices[7:9] = (0, 0)
        elif mode == "deny-entry" and 3 < gap <= 5.2 and radial < -.075 and not obs.opponent.on_ground:
            choices[2:6] = (2, 0, 0, 0)
        elif mode == "guard-entry" and 2.9 <= gap <= 4.1 and radial < -.04 and vy < -.015:
            choices[6] = 0
            choices[8] = 1 if obs.own.blocking else 2

    def measure_action(self, obs, action):
        super().measure_action(obs, action)
        gap = bearing(obs)[3]
        region = "contact" if gap <= 3.4 else "mid" if gap < 6 else "far"
        context = region + ("_flee" if self.now_fleeing else "_other")
        move = action.movement
        self.stats.update({f"{context}_{name}": value for name, value in (
            ("ticks", 1), ("lateral", move.left or move.right), ("forward", move.forward),
            ("back", move.back), ("jump", move.jump), ("sprint", move.sprint), ("sneak", move.sneak),
            ("block", bool(action.right_click and action.right_click.held)), ("taps", action.attack_presses),
            ("up", action.pitch < -20), ("turn45", abs(action.yaw - obs.own.yaw) >= 45),
        )})

    def measure_frame(self, frame):
        super().measure_frame(frame)
        hits = frame.server.attacks
        self.stats.update(
            critical_overrides=sum(h.intent.attacker == self.player and h.damage.accepted and
                                   h.damage.critical_eligible and not h.damage.base_knockback for h in hits),
            own_sprint_clears=sum(e.packet.player == self.player and e.stage is Stage.APPLIED and
                                  isinstance(e.packet.payload, OwnSprintFlag) and not e.packet.payload.active
                                  for e in frame.packets),
        )

    def advance(self, profile=None):
        # The relevant receipt may be inside the current server frame and precede
        # the next decision. Use the client-visible applied-velocity feature time.
        request = super().advance(profile)
        if request and request[0] == self.player:
            feedback = self.scheduler.feedback(self.player)
            now = feedback.time_ns
            last = feedback.velocity_at
            self.velocity_pending = last is not None and last != self.last_probe_velocity and 0 <= now - last <= 50_000_000
            if last is not None:
                self.last_probe_velocity = last
        return request


def fight(task):
    label, rival, cap, intervention, first, count, independent = task
    actor = audit.actor_for(label, cap)
    other = audit.actor_for(rival, 30) if rival in audit.PATHS else None
    games = []
    for k in range(first, first + count):
        seed = (INDEPENDENT_SEED if independent else SEED) + k
        rng = Random(seed)
        armor = rng.choice(ARMOR_CROSS)
        band = ("close", "approach", "long")[k % 3]
        links = (((0, 0), (0, 0)), ((40, 40), (100, 100)), ((100, 100), (40, 40)))[(k // 3) % 3]
        if independent:
            links = (((0, 0), (0, 0)), ((5, 15), (82, 18)), ((82, 18), (5, 15)),
                     ((30, 10), (20, 20)), ((18, 82), (15, 5)), ((15, 5), (18, 82)))[k % 6]
            band = ("close", "approach", "long")[(k // 6) % 3]
        for side in (0, 1):
            rtt_ranges = tuple((sum(pair), sum(pair)) for pair in links) if independent else links
            job = MixedJob(seed, side, rival, "technique", band, armor, rtt_ranges, 45, tick_limit=320)
            game = ProbeGame(job, actor, audit.sustained_v2.FROZEN, other=other,
                             intervention=intervention, combat_rules=RULES.get(intervention, VANILLA))
            if independent:
                role_links = tuple(LinkTiming(out*MS_NS, inc*MS_NS) for out, inc in links)
                game.scheduler._links = role_links if side == 0 else role_links[::-1]
            if intervention in CYCLE_CANDIDATES:
                stream = Random(seed)
                for _ in range(3):
                    stream.getrandbits(64)
                # AuditGame swaps the seed pair when the learner occupies slot one.
                rival_seed = tuple(stream.getrandbits(48) for _ in range(2))[1-side]
                game.rival = ReentryCycle(rival_seed, CYCLE_CANDIDATES[intervention]).act
            games.append(game)
    return [dict(label=label, cap=cap, intervention=intervention, **b.row) for b in play_cohort(games)]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("models", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--pairs", type=int, default=12)
    p.add_argument("--workers", type=int, default=6)
    group = p.add_mutually_exclusive_group()
    group.add_argument("--reentry-counters", action="store_true")
    group.add_argument("--reentry-candidates", action="store_true")
    group.add_argument("--independent", action="store_true")
    group.add_argument("--timing-control", action="store_true")
    args = p.parse_args()
    if min(args.pairs, args.workers) < 1:
        p.error("pairs and workers must be positive")
    models = json.loads(args.models.read_text())
    tasks = set()
    for label, rival, cap, mode in product(("A223", "B223"), ("Max", "ReentryCycleEarly"), (6, 30),
                                           ("base", "pick-only", "one-press", "quiet-far", "keep-local-motion",
                                            "no-jump", "no-velocity-jump")):
        tasks.add((label, rival, cap, mode))
    for label, rival, mode in product(("B223",), ("Easy", "Hard", "A223"),
                                     ("base", "straight", "alternate", "circle", "counter")):
        tasks.add((label, rival, 30, mode))
    for label, rival, mode in product(("A223", "B223"), ("Max", "ReentryCycleEarly"),
                                     ("momentum", "reported")):
        tasks.add((label, rival, 30, mode))
    if args.reentry_counters:
        tasks = set(product(("A223", "B223"), ("ReentryCycleEarly", "HumanReentryLive"), (6, 30),
                            ("base", "intercept", "deny-entry", "guard-entry")))
    if args.reentry_candidates:
        tasks = set(product(("A223", "B223"), ("ReentryCycleEarly",), (6, 30), CYCLE_CANDIDATES))
    if args.independent:
        labels, caps = ("A223", "B223"), (6, 30)
        tasks = set(product(labels, ("ReentryCycleEarly", "HumanReentryLive", "Max", "P4"), caps,
                            ("base", "one-press")))
        tasks.update(product(labels, ("ReentryCycleEarly", "HumanReentryLive"), caps, ("intercept",)))
        tasks.update(product(labels, ("ReentryCycleEarly", "HumanReentryLive", "P4"), caps, ("quiet-far",)))
    if args.timing_control:
        tasks = set(product(("A223", "B223"), ("ReentryCycleEarly", "Max"), (12, 30),
                            ("base", "one-press", "ignore-own-sprint-sync")))
    work = [(*task, i, min(4, args.pairs-i), args.independent or args.timing_control) for task in sorted(tasks) for i in range(0, args.pairs, 4)]
    with args.output.open("x", buffering=1) as stream, ProcessPoolExecutor(
            args.workers, mp_context=get_context("spawn"), initializer=audit.initialize, initargs=(models, "")) as pool:
        for rows in pool.map(fight, work):
            for row in rows:
                print(json.dumps(row), file=stream)


if __name__ == "__main__":
    main()
