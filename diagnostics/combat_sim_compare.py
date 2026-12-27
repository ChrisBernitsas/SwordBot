"""Small controlled Max/Fixed comparison with a common scripted sparring partner."""

import json
from collections import Counter
from math import hypot
from statistics import mean

from learning.pilot_env import scenario
from physics.duel import TargetingYaw
from physics.fixed_rule import FixedRuleOpponent
from physics.scripted import ScriptedOpponent


def match(seed, bot, name, distance):
    scheduler, seeds, _ = scenario(seed, bool(bot), 0, TargetingYaw.BODY,
                                  half_separation=(distance / 2,) * 2, yaw_offset=0)
    controllers = [None, None]
    controllers[bot] = (FixedRuleOpponent(seeds[0]) if name == "fixed"
                        else ScriptedOpponent("Max", seed=seeds[0]))
    controllers[1 - bot] = ScriptedOpponent("Medium", seed=seeds[1])
    metrics = Counter()
    wire = []
    outgoing = []
    first = None

    def act(player, _, observation):
        action = controllers[player].act(observation)
        if player == bot:
            metrics.update(ticks=1, taps=action.attack_presses, lateral=int(action.movement.left or action.movement.right),
                           sprint=int(observation.own.movement.sprinting), jump=int(action.movement.jump))
        return action

    while True:
        frame = scheduler.step_observed(act).server
        for event in frame.attacks:
            incoming = event.intent.target == bot
            if not incoming:
                metrics.update(requests=1, admitted=int(event.admitted), accepted=int(event.damage.accepted),
                               accepted_sprint=int(event.damage.accepted and event.damage.sprint_bonus),
                               overrides=int(event.damage.kind.value == "additional"),
                               accepted_crit=int(event.damage.accepted and event.damage.critical_eligible))
            if event.damage.accepted and first is None:
                first = frame.tick
            if event.velocity:
                x, y, z = event.velocity.wire
                (wire if incoming else outgoing).append((hypot(x, z) / 8000, y / 8000))
        if frame.outcome:
            return dict(metrics=metrics, wire=wire, outgoing=outgoing, first=first, ticks=frame.tick,
                        win=frame.outcome.winner == bot, timeout=frame.outcome.winner is None)


def main():
    for name in ("max", "fixed"):
        for distance in (8, 10):
            rows = [match(39102200 + i, side, name, distance) for i in range(12) for side in (0, 1)]
            metrics = sum((r["metrics"] for r in rows), Counter())
            wire = [v for r in rows for v in r["wire"]]
            outgoing = [v for r in rows for v in r["outgoing"]]
            print(json.dumps(dict(opponent=name, distance=distance, n=len(rows),
                                  wins=sum(r["win"] for r in rows), timeouts=sum(r["timeout"] for r in rows),
                                  first_s=mean(r["first"] for r in rows if r["first"] is not None) / 20,
                                  mean_ticks=mean(r["ticks"] for r in rows), metrics=metrics, wire_count=len(wire),
                                  wire_mean=[mean(v[i] for v in wire) for i in (0, 1)],
                                  outgoing_mean=[mean(v[i] for v in outgoing) for i in (0, 1)])))


if __name__ == "__main__":
    main()
