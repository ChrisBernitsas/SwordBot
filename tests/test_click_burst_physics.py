from contextlib import redirect_stdout
from io import StringIO
import json
import unittest

from diagnostics.analyze_click_burst import attack_outcomes, index_ticks, report_trial, timing_class
from diagnostics.click_burst import client_sockets, require_setup, socket_rows


def down(seq, tick):
    return dict(type="input", seq=seq, tick=tick, binding="attack", down=True, device="mouse",
                aim={"focus": True, "cached": {"kind": "ENTITY", "id": 3}})


class BurstDiagnosticsTests(unittest.TestCase):
    def test_background_target_uses_gameplay_without_keyboard_or_mouse_focus(self):
        setup = dict(survival=True, empty_hand=True, armor_empty=True, sprinting=False,
                     pause=False, perspective=0, screen="", active=False, focused=False)
        require_setup("lunar", setup)
        with self.assertRaisesRegex(RuntimeError, "foreground"):
            require_setup("oneclient", setup, focus=True)
        require_setup("oneclient", dict(setup, active=True, focused=True), focus=True)
        for key, value, error in (("armor_empty", False, "armor"), ("screen", "GuiIngameMenu", "menu"),
                                  ("perspective", 1, "first-person"), ("pause", True, "pause")):
            with self.subTest(key=key), self.assertRaisesRegex(RuntimeError, error):
                require_setup("lunar", dict(setup, **{key: value}))

    def test_socket_gate_requires_own_listener_and_two_distinct_loopback_peers(self):
        snapshot = """p10
n127.0.0.1:25565
n127.0.0.1:25565->127.0.0.1:50001
n127.0.0.1:25565->127.0.0.1:50002
p20
n127.0.0.1:50001->127.0.0.1:25565
p21
n127.0.0.1:50002->127.0.0.1:25565
"""
        rows = tuple(socket_rows(snapshot))
        self.assertEqual(client_sockets(rows, 10), {20, 21})
        for connections, pid in ((rows, 11), (rows[:-1], 10),
                                 (((10, "*:25565"), *rows[1:]), 10),
                                 (tuple(socket_rows(snapshot.replace("127.0.0.1:50002", "192.0.2.1:50002"))), 10)):
            with self.assertRaises(RuntimeError):
                client_sockets(connections, pid)

    def test_same_and_consecutive_classification_uses_complete_tick_markers(self):
        records = [{"type": kind, "tick": tick, "seq": seq} for kind, tick, seq in (
            ("tick_start", 10, 0), ("tick", 10, 7), ("tick_start", 11, 8), ("tick", 11, 12),
            ("tick_start", 12, 13),
        )]
        ticks = index_ticks(records)
        self.assertEqual(timing_class([down(1, 10), down(4, 10)], ticks), "same tick")
        self.assertEqual(timing_class([down(1, 10), down(9, 11)], ticks), "consecutive ticks")
        self.assertEqual(timing_class([down(9, 11), down(14, 12)], ticks), "incomplete tick markers")
        self.assertEqual(timing_class([down(1, 10)], ticks), "1 down edges")

    def test_same_tick_wire_drains_and_damage_rejection_remain_distinct(self):
        client = [{"type": "tick_start", "tick": 10, "seq": 0}, down(1, 10), down(3, 10),
                  {"type": "swing_send", "seq": 5}, {"type": "attack", "seq": 6},
                  {"type": "swing_send", "seq": 7}, {"type": "attack", "seq": 8},
                  {"type": "tick", "tick": 10, "seq": 9}]
        hp20 = [{"id": 4}, {"id": 3, "health": 20, "resistance": 0, "max_resistance": 20, "last_damage": 0}]
        hp19 = [{"id": 4}, {"id": 3, "health": 19, "resistance": 20, "max_resistance": 20, "last_damage": 1}]
        server = [
            dict(type="attack_begin", seq=20, states=hp20, target=3, player=4),
            dict(type="damage_begin", incoming=1, attacker=4, player=3),
            dict(type="damage_end", accepted=True, attacker=4, player=3),
            dict(type="attack_end", states=hp19, target=3, player=4, tick=100),
            dict(type="attack_begin", seq=24, states=hp19, target=3, player=4),
            dict(type="damage_begin", incoming=1, attacker=4, player=3),
            dict(type="damage_end", accepted=False, attacker=4, player=3),
            dict(type="attack_end", states=hp19, target=3, player=4, tick=100),
        ]
        outcomes = attack_outcomes(server)
        output = StringIO()
        with redirect_stdout(output):
            report_trial({"trial": 1, "gap_ms": 6, "yaw": 0}, client[1:3], index_ticks(client),
                         {6: outcomes[20], 8: outcomes[24]})
        result = json.loads(output.getvalue())
        self.assertEqual(result["timing"], "same tick")
        self.assertEqual(result["click_wire_order"], ["C0A", "C02", "C0A", "C02"])
        self.assertEqual([row["outcome"] for row in result["attacks"]], ["accepted", "hurt-resistance rejection"])
        self.assertEqual([row["health_drop"] for row in result["attacks"]], [1, 0])
