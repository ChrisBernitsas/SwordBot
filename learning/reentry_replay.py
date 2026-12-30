"""Short recorded-state forks with an input sensitivity control and causal policies."""

import argparse
from bisect import bisect_right
import json
from math import hypot
from pathlib import Path

from learning import human_reentry_benchmark as bench
from learning.human_reentry import HumanReentry, wrap
from physics.damage import PlayerDamageState, Weapon
from physics.duel import Duel, DuelAction, DuelConfig, PlayerSetup, TargetingYaw
from physics.equipment import FULL_DIAMOND
from physics.item_use import RightClick
from physics.movement import ClientMovement, MovementInput
from physics.scheduler import DuelScheduler, TickClock

WINDOW = 24
ANCHOR = 150  # milliseconds before authoritative maximum separation


def setup(sample, authoritative):
    me = sample["me"]
    move = ClientMovement(tuple(me["pos"]), tuple(sample["motion"]), me["ground"],
                          sprint_ticks=600 if me["sprinting"] else 0)
    damage = PlayerDamageState(health=authoritative["health"],
                               hurt_resistant_time=authoritative["resistance"],
                               max_hurt_resistant_time=authoritative["max_resistance"],
                               hurt_time=me["hurt"], last_damage=authoritative["last_damage"],
                               armor_points=20, blocking=me["blocking"])
    return PlayerSetup(move, damage, Weapon.DIAMOND_SWORD, me["yaw"], me["pitch"], sample["fall"],
                       tuple(authoritative["motion"]), FULL_DIAMOND)


def held(row):
    keys = row["keys"]
    return MovementInput(forward=keys["w"], back=keys["s"], left=keys["a"], right=keys["d"],
                         jump=keys["jump"], sprint=keys["sprint"] or row["me"]["sprinting"])


def tracked_actions(samples, events, index, learned, *, attack_cap=1):
    """Open-loop inputs, with no subsequent pose injection.

    The physical client control aggregates attack/use edges by local tick.
    Synthetic bot taps have no physical edges, so use its swing sends instead.
    """
    edges, starts = {}, {}
    sample_times = [s["ms"] for s in samples]
    for e in events:
        if e["type"] == "input" and e["down"]:
            edges.setdefault(e["tick"], []).append(e["binding"])
        elif learned and e["type"] == "swing_send":
            t = bisect_right(sample_times, e["ms"] - 1)
            if t < len(samples):
                edges.setdefault(samples[t]["tick"], []).append("attack")
        elif learned and e["type"] == "use_send":
            t = bisect_right(sample_times, e["ms"] - 1)
            if t < len(samples):
                starts[samples[t]["tick"]] = True

    def act(tick, observation):
        i = index + tick + 1
        if i >= len(samples):
            return DuelAction()
        before, after = samples[i - 1], samples[i]
        if after["tick"] != before["tick"] + 1:
            return DuelAction()
        own = observation.own
        keys = after["keys"]
        bindings = edges.get(after["tick"], ())
        return DuelAction(held(after), own.yaw + wrap(after["me"]["yaw"] - before["me"]["yaw"]),
                          max(-90., min(90., own.pitch + after["me"]["pitch"] - before["me"]["pitch"])),
                          attack_presses=min(attack_cap, bindings.count("attack")), attack_held=keys["attack"] and not learned,
                          right_click=RightClick(int("use" in bindings or after["tick"] in starts), keys["use"]))

    return act


def forks(row, dataset):
    samples = [row["human"], row["bot"]]
    actual_frames = row["server"]
    for phase in row["phases"]:
        if not phase["reclosed"] or phase["evidence"] not in ("turn_and_run", "backpedal") or phase["ticks"] < 10:
            continue
        # Choose the window retrospectively, then seed from data at or before its anchor.
        anchor = phase["peak_ms"] - ANCHOR
        frame = next((f for f in reversed(actual_frames) if f["ms"] <= anchor), None)
        if not frame or any(frame[p]["health"] <= 0 for p in ("human", "bot")):
            continue
        indices = [bisect_right([p["ms"] for p in side], anchor) - 1 for side in samples]
        if min(indices) < 0:
            continue
        setups = [setup(side[i], frame[p]) for side, i, p in zip(samples, indices, ("human", "bot"), strict=True)]
        raw_controls = [tracked_actions(samples[0], row["human_events"], indices[0], False),
                        tracked_actions(samples[1], row["bot_events"], indices[1], True)]
        rival = row["opponent"].split("-")[0]
        rival = rival.upper() if rival.startswith("v") else rival.capitalize()
        budget_end = min(anchor + WINDOW * 50, phase["end_contact_ms"])
        ticks = max(1, (budget_end - anchor) // 50)
        actual = [h for h in row["attacks"] if anchor < h["ms"] < anchor + ticks * 50 and
                  h["kind"] in ("fresh", "override")]
        expected = [sum(h["hp_delta"] for h in actual if h["actor"] == who) for who in ("human", "bot")]
        for cap in (0, 27, 65, 180):
            seed = 12_610_000 + row["round"] * 100 + phase["number"]
            game = Duel(*setups, seed=seed, config=DuelConfig(max_ticks=ticks, targeting_yaw=TargetingYaw.BODY))
            clocks = tuple(TickClock(max(0, min(49, side[i]["ms"] + 50 - anchor)) * 1_000_000)
                           for side, i in zip(samples, indices, strict=True))
            scheduler = DuelScheduler(game, client_clocks=clocks, timing_seed=seed)
            human = HumanReentry(seed, yaw_cap=cap) if cap else None
            if rival in bench._MODELS:
                other = bench.Historical(bench._MODELS[rival], seed + 1, sampled=row["opponent"].endswith("sampled")).act
            else:
                other = bench.opponent(rival, seed + 1)

            def act(player, tick, obs):
                if not cap:
                    return raw_controls[player](tick, obs)
                return (other if player else human.act)(obs)

            hits, critical, damage = [0, 0], [0, 0], [0., 0.]
            first, min_gap = None, float("inf")
            while game.outcome is None:
                result = scheduler.step_observed(act)
                a, b = (s.feet for s in game.server)
                min_gap = min(min_gap, hypot(a[0]-b[0], a[2]-b[2]))
                for attack in result.server.attacks:
                    if not attack.damage.accepted:
                        continue
                    who = attack.intent.attacker
                    if first is None:
                        first = who
                    hits[who] += 1
                    damage[who] += attack.damage.applied_damage
                    critical[who] += attack.damage.critical_eligible
            yield dict(dataset=dataset, round=row["round"], phase=phase["number"], cap=cap, anchor_ms=anchor,
                       first=first, hits=hits, critical=critical, damage=damage, min_gap=min_gap,
                       expected_damage=expected, expected_first=actual[0]["actor"] if actual else None,
                       expected_crit=any(h["critical_signature"] and h["actor"] == "human" for h in actual))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("index", type=Path, nargs="+")
    args = p.parse_args()
    bench.initialize({}, ("V3", "V4"))
    for path in args.index:
        with path.open() as stream:
            for line in stream:
                for result in forks(json.loads(line), path.stem):
                    print(json.dumps(result))


if __name__ == "__main__":
    main()
