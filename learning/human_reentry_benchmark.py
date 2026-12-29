"""Paired fresh offline duels for the reconstructed and fixed-parameter tuned strategies."""

import argparse
from collections import Counter
import hashlib
from itertools import product
import json
from math import hypot
from multiprocessing import get_context
from pathlib import Path

from learning.bedwars_mixed import DISTANCE_BANDS
from learning.bedwars_rollout import Historical, load_snapshot
from learning.bedwars_space import LOADOUT
from learning.engagement_benchmark import rival_for
from learning.human_reentry import HumanReentry, TunedSpacer
from learning.pilot_env import LoadoutOptions, scenario
from physics.duel import AttackIntent, TargetingYaw
from physics.knockback import decode_velocity_packet
from physics.practice_hacker import PracticeHacker
from physics.scheduler import Stage

FRESH_SEED = 326_400_000
CAPS = (27, 45, 65, 90, 180)
KITS = {"diamond": (LoadoutOptions(), LoadoutOptions()),
        "mixed_mirror": (LOADOUT, LOADOUT),
        "mixed_deficit": (LOADOUT, LoadoutOptions()),
        "diamond_advantage": (LoadoutOptions(), LOADOUT)}
LATENCY = {"zero": ((0, 0), (0, 0)), "own_lag": ((85, 120), (10, 30)),
           "rival_lag": ((10, 30), (85, 120))}
_MODELS = {}
_PARAMS = {}


def initialize(tuning, learned):
    import torch

    global _MODELS, _PARAMS
    torch.set_num_threads(1)
    _PARAMS = tuning
    labels = {"B-73907": "B-73907", "V3": "FrozenV3", "V4": "FrozenV4"}
    if labels.keys() & set(learned):
        from learning.bedwars_evolving_league import checkpoint_catalog
        from learning.bedwars_league_equipment import verified_snapshot

        catalog = checkpoint_catalog()
        _MODELS.update({name: load_snapshot(verified_snapshot(*catalog[label][:4]))
                        for name, label in labels.items() if name in learned})


def opponent(name, seed):
    if name in _MODELS:
        return Historical(_MODELS[name], seed).act
    script = PracticeHacker(seed) if name.upper() == "P4" else rival_for(name, seed)
    return getattr(script, "act", script)


def run(job):
    index, seed, slot, rival, variant, cap, band, kit, latency = job
    scheduler, seeds, rtt = scenario(seed, bool(slot), 0, TargetingYaw.BODY,
                                    half_separation=tuple(x / 2 for x in DISTANCE_BANDS[band]),
                                    yaw_offset=25 if index % 2 else 85, loadouts=KITS[kit],
                                    role_rtt_ranges=LATENCY[latency], max_ticks=500)
    agent = (HumanReentry(seeds[0], yaw_cap=cap) if variant == "human" else
             TunedSpacer(_PARAMS, seeds[0], yaw_cap=cap))
    other = opponent(rival, seeds[1])
    counts = Counter()
    began_exit = False

    def act(player, _, observation):
        nonlocal began_exit
        if player != slot:
            return other(observation)
        phase = agent.phase
        action = agent.act(observation)
        if phase != agent.phase:
            counts[f"entered_{agent.phase}"] += 1
            began_exit |= agent.phase in ("exit", "back")
        counts["decisions"] += 1
        counts["presses"] += action.attack_presses
        counts["jumps"] += action.movement.jump
        counts["use_down"] += action.right_click.held
        return action

    first_after_exit = None
    first_hit = None
    while scheduler.duel.outcome is None:
        tick = scheduler.step_observed(act)
        for event in tick.packets:
            if event.stage is Stage.GENERATED and isinstance(event.packet.payload, AttackIntent) and event.packet.player == slot:
                counts["attack_sends"] += 1
        for event in tick.server.attacks:
            mine = event.intent.attacker == slot
            prefix = "own" if mine else "rival"
            damage = event.damage
            counts[f"{prefix}_attempts"] += 1
            if not damage.accepted:
                continue
            if first_hit is None:
                first_hit = prefix
            if first_after_exit is None and began_exit:
                first_after_exit = prefix
            counts[f"{prefix}_hits"] += 1
            counts[f"{prefix}_damage"] += damage.applied_damage
            counts[f"{prefix}_crits"] += damage.critical_eligible
            if event.velocity is not None:
                x, _, z = decode_velocity_packet(event.velocity.wire)
                counts[f"{prefix}_wire_h"] += hypot(x, z)
                counts[f"{prefix}_wire_n"] += 1

    result = tick.server.outcome
    return dict(seed=seed, slot=slot, rival=rival, variant=variant, cap=cap, band=band, kit=kit,
                latency=latency, rtt=rtt, won=result.winner == slot, draw=result.winner is None,
                reason=result.reason.value, ticks=tick.server.tick, first_hit=first_hit, first_after_exit=first_after_exit,
                final_health=[scheduler.duel.server[p].damage.health for p in (slot, 1-slot)], counts=counts)


def jobs(rivals, pairs):
    cells = product(rivals, DISTANCE_BANDS, KITS, LATENCY, range(pairs))
    for index, (rival, band, kit, latency, _) in enumerate(cells):
        for slot, variant, cap in product((0, 1), ("tuned", "human"), CAPS):
            yield index, FRESH_SEED + index, slot, rival, variant, cap, band, kit, latency


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tuning", type=Path, default=Path(__file__).with_name("reentry_tuned.json"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--rivals", nargs="+", default=["Max", "Fixed", "B-73907"])
    parser.add_argument("--pairs", type=int, default=1)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    tuning = json.loads(args.tuning.read_bytes())
    print(f"Tuning SHA256 {hashlib.sha256(args.tuning.read_bytes()).hexdigest()}", flush=True)
    with args.output.open("x", buffering=1) as stream:
        with get_context("spawn").Pool(args.workers, initialize, (tuning, args.rivals)) as pool:
            for row in pool.imap(run, jobs(args.rivals, args.pairs), chunksize=3):
                print(json.dumps(row), file=stream)


if __name__ == "__main__":
    main()
