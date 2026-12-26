import hashlib
import struct
import unittest
from dataclasses import replace

from physics.benchmark import run_match
from physics.damage import Weapon
from physics.duel import ClientState, Observation, OpponentView
from physics.movement import ClientMovement
from physics.scripted import LEVELS, ScriptedOpponent


def bits(value):
    return f"{int.from_bytes(struct.pack('>f', value), 'big'):x}"


def oracle_view(tick):
    own = ClientState(
        ClientMovement((tick % 5 / 8, 4.5 if tick % 17 == 8 else 4., tick % 7 / 8),
                       (0, 0, 0), tick % 17 != 8), 20, Weapon.EMPTY_HAND,
        725.0 if tick % 13 == 0 else tick % 7 - 3.0, tick % 9 - 4.0,
        hurt_time=10 if tick % 19 == 0 else 0,
    )
    opponent = OpponentView(((tick % 11 - 5) / 8, 4.5 if tick % 13 == 5 else 4., 1.75 + tick % 16 / 8),
                            180, 0, True, False, Weapon.EMPTY_HAND, False, 7 if tick % 11 < 3 else 0)
    return Observation(own, opponent)


def oracle_lines():
    for level in LEVELS:
        bot = ScriptedOpponent(level, seed=93852)
        for tick in range(160):
            action = bot.act(oracle_view(tick))
            m = action.movement
            flags = (action.attack_presses | (m.forward << 1) | (m.left << 2) | (m.right << 3)
                     | (m.jump << 4) | (m.sprint << 5))
            yield f"{bits(action.yaw)} {bits(action.pitch)} {flags}\n"


class ScriptedTests(unittest.TestCase):
    def test_matches_seeded_java_reference_vectors(self):
        # From java com.example.ScriptedOracle with src/BotBrain.java.
        self.assertEqual(hashlib.sha256("".join(oracle_lines()).encode()).hexdigest(),
                         "88d3cfa59575dced68cc3ef8211b56c3e080668d00f1691270341354840cb34e")

    def test_hard_uses_delivered_hurt_and_single_tap(self):
        view = oracle_view(4)
        own = replace(view.own, yaw=0., pitch=0., hurt_time=10)
        target = replace(view.opponent, feet=(own.movement.position[0], 4, 2.5), hurt_time=0)
        bot = ScriptedOpponent("Hard", seed=0)
        first = bot.act(Observation(own, target))
        second = bot.act(Observation(own, target))
        self.assertEqual((first.attack_presses, first.attack_held, first.movement.forward), (1, False, False))
        self.assertEqual((second.attack_presses, second.movement.forward), (0, True))
        self.assertTrue(first.movement.jump)
        fresh = ScriptedOpponent("Max")
        self.assertEqual(fresh.act(Observation(own, replace(target, hurt_time=10))).attack_presses, 0)

    def test_benchmark_duels_are_reproducible_with_and_without_latency(self):
        for mode in ("direct", "causal", "latency"):
            for index in (6, 7):
                run = run_match(index, 19, 100, mode)
                self.assertEqual(run_match(index, 19, 100, mode), run)
                self.assertGreater(run.accepted, 0)
                self.assertGreaterEqual(run.presses, run.attempts)
        self.assertEqual(run_match(6, 19, 100, "causal").levels, ("Easy", "Max"))
        self.assertEqual(run_match(7, 19, 100, "causal").levels, ("Max", "Easy"))
