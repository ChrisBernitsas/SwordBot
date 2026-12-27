"""Paired held-out audits of the fixed-rule controller and its three changes."""

import argparse
from contextlib import nullcontext
import json
from dataclasses import replace
from itertools import product
from unittest.mock import patch

from learning.pilot_env import play
from physics.duel import Duel, TargetingYaw
from physics.fixed_rule import FixedRuleOpponent, has_pick
from physics.scripted import ScriptedOpponent


def evaluate(factory, rival, base, n, latency=75, targeting=TargetingYaw.BODY, layout=None):
    rows = [[play(base + i, side, None, factory, opponent_factory=rival,
                  max_rtt_ms=latency, targeting=targeting, scenario_options=layout)
             for side in (False, True)] for i in range(n)]
    flat = [match for pair in rows for match in pair]
    totals = lambda key: sum(getattr(match, key) for match in flat)
    return dict(matches=len(flat), wins=sum(m.score == 1 for m in flat),
                timeouts=totals("timeout"), seat_wins=[sum(pair[i].score == 1 for pair in rows) for i in (0, 1)],
                dealt=totals("dealt") / len(flat), received=totals("received") / len(flat),
                taps=totals("taps"), requests=totals("requests"), admitted=totals("admitted"), hits=totals("hits"))


class RateLimited:
    def __init__(self, seed, gap):
        self.rule = FixedRuleOpponent(seed)
        self.gap = gap
        self.until_tap = 0

    def act(self, observation):
        action = self.rule.act(observation)
        self.until_tap = max(0, self.until_tap - 1)
        if not action.attack_presses or self.until_tap:
            return replace(action, attack_presses=0)
        self.until_tap = self.gap
        return action


class CounterOpponent:
    """Exact present-pose aim, sprint pursuit, and a visible-hurt tap filter."""

    def __init__(self, seed):
        self.steering = ScriptedOpponent("Max", seed=seed)

    def act(self, observation):
        action = self.steering.act(observation)
        return replace(action, movement=replace(action.movement, forward=True, left=False, right=False),
                       attack_presses=int(observation.opponent.hurt_time <= 2 and has_pick(
                           observation, action.yaw, action.pitch)))


def slowdown_audit():
    """Alter only local attack prediction, with unchanged server admission and damage."""
    for prediction in (True, False):
        for gap in (1, 5):
            trial = nullcontext() if prediction else patch.object(Duel, "_predict_client_attack", lambda *_: None)
            with trial:
                results = evaluate(lambda seed: RateLimited(seed, gap),
                                   lambda seed: ScriptedOpponent("Medium", seed=seed), 97_431_000, 32)
            print(json.dumps(dict(test="local_prediction", prediction=prediction, min_tap_gap=gap,
                                  **results)), flush=True)


def main():
    emit = lambda row: print(json.dumps(row), flush=True)
    factory = lambda level: lambda seed: ScriptedOpponent(level, seed=seed)
    emit(dict(test="original_reproduction", **evaluate(FixedRuleOpponent, factory("Medium"), 66_000_000, 40)))
    for tap, forward, jump in product(("medium", "wait_visible", "geometry"), (False, True), (False, True)):
        def candidate(seed):
            return FixedRuleOpponent(seed, tap_rule=tap, force_forward=forward, jump_reset=jump)
        results = evaluate(candidate, factory("Medium"), 97_410_000, 24)
        emit(dict(test="ablation", tap=tap, forward=forward, jump=jump, **results))
    for gap in (1, 2, 3, 5, 8):
        emit(dict(test="attack_cadence", min_tap_gap=gap,
                  **evaluate(lambda seed: RateLimited(seed, gap), factory("Medium"), 97_415_000, 24)))
    for i, (name, opponent, rtt, targeting, geometry) in enumerate((
        ("Easy", factory("Easy"), 75, TargetingYaw.BODY, None),
        ("Medium", factory("Medium"), 75, TargetingYaw.BODY, None),
        ("Hard", factory("Hard"), 75, TargetingYaw.BODY, None),
        ("Max", factory("Max"), 75, TargetingYaw.BODY, None),
        ("Counter", CounterOpponent, 75, TargetingYaw.BODY, None),
        ("Mirror", FixedRuleOpponent, 75, TargetingYaw.BODY, None),
        ("Medium zero latency", factory("Medium"), 0, TargetingYaw.BODY, None),
        ("Medium high latency", factory("Medium"), 150, TargetingYaw.BODY, None),
        ("Medium close", factory("Medium"), 75, TargetingYaw.BODY, dict(half_separation=(.55, 1.5), yaw_offset=45)),
        ("Medium far", factory("Medium"), 75, TargetingYaw.BODY, dict(half_separation=(2.8, 4), yaw_offset=80)),
        ("Medium stock", factory("Medium"), 75, TargetingYaw.HEAD, None),
    )):
        def candidate(seed):
            return FixedRuleOpponent(seed, targeting=targeting)
        emit(dict(test="generalization", rival=name, max_rtt_ms=rtt, targeting=targeting.value, layout=geometry,
                  **evaluate(candidate, opponent, 97_420_000 + i * 1000, 24, rtt, targeting, geometry)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--slowdown", action="store_true", help="run only the local sprint-prediction ablation")
    if parser.parse_args().slowdown:
        slowdown_audit()
    else:
        main()
