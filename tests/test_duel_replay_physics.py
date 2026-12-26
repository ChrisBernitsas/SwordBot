import tempfile
import unittest
from pathlib import Path

from physics.trace_timing import packet_alignment, packet_pairs
from physics.validate_duel import Metrics, action, client_input_edges, inspect_attacks, inspect_moves, packet_trajectories, read_trace, replay


KEYS = dict(w=False, s=False, a=False, d=False, jump=False, sprint=False, attack=False, use=False)


def state(entity, z):
    return dict(id=entity, pos=[0, 4, z], motion=[0, -0.0784, 0], ground=True, yaw=0, pitch=0,
                sprinting=False, blocking=False, fall=0, health=20, armor=0,
                resistance=0, max_resistance=20, last_damage=0, hurt=0, item=0)


def client(entity, z):
    rows = [{"type": "start", "me": entity}]
    for tick in range(3):
        own = {"headYaw": 0, **state(entity, z + int(tick == 1))}
        rows.append(dict(type="tick", tick=tick, me=own, motion=own["motion"], health=20, item=0, keys=KEYS))
    return rows


class DuelReplayTests(unittest.TestCase):
    def test_open_loop_preserves_prediction_across_a_displaced_observation(self):
        snapshots = [
            dict(type="tick_end", tick=100 + tick, states=[state(11, 0), state(17, 2)])
            for tick in range(3)
        ]
        server = [{"type": "start"}, *snapshots, {"type": "end"}]
        clients = client(11, 0), client(17, 2)
        metrics, order, compared = replay(server, clients, (100, 0, 0), 2, 4, 0)
        self.assertEqual(metrics.errors["A client position (blocks)"], [1, 0])
        self.assertLess(max(metrics.errors["A server motion (blocks/tick)"]), 2e-9)
        self.assertEqual(order, [])
        self.assertEqual(compared, 2)

    def test_authoritative_attack_checks_use_damage_boundary_and_packet_in_order(self):
        before = [state(11, 0), state(17, 2)]
        after = [before[0], {**before[1], "health": 19, "resistance": 20}]
        rows = [
            dict(type="attack_begin", player=11, target=17, states=before),
            dict(type="damage_begin", player=17, attacker=11, incoming=1, states=before),
            dict(type="damage_end", player=17, attacker=11, accepted=True, states=after),
            dict(type="velocity_send", player=11, target=17, raw=[0, 2886, 3200], states=after),
            dict(type="velocity_send", player=17, target=17, raw=[0, 2886, 3200], states=after),
            dict(type="attack_end", player=11, target=17, states=after),
        ]
        metrics = Metrics()
        inspect_attacks(rows, metrics)
        self.assertEqual(metrics.errors["same-input velocity (wire units)"], [0])
        self.assertEqual(metrics.errors["same-input final health (HP)"], [0])
        self.assertEqual(metrics.counts["same-input damage acceptance"], 1)
        self.assertEqual(metrics.flags["same-input damage acceptance"], 0)

    def test_shadow_probe_reports_actual_motion_difference(self):
        before = [state(11, 0), state(17, 2)]
        after = [{**before[0], "motion": [0.125, -0.0784, 0]}, before[1]]
        metrics = Metrics()
        inspect_moves([
            dict(type="move_begin", player=11, states=before),
            dict(type="move_end", player=11, states=after),
        ], metrics, 4)
        self.assertAlmostEqual(metrics.errors["same-input shadow mover motion (blocks/tick)"][0], 0.125)
        self.assertLess(metrics.errors["same-input shadow neighbor motion (blocks/tick)"][0], 1e-12)

    def test_observed_block_is_an_explicit_input_sensitivity_mode(self):
        row = dict(keys=KEYS, item=267, me=dict(headYaw=0, pitch=0, blocking=True))
        self.assertFalse(action(row, (), 17, "key").block)
        self.assertTrue(action(row, (), 17, "observed").block)

    def test_exact_packet_segment_uses_distinct_fields_to_anchor_repeated_reports(self):
        self.assertIsNone(packet_alignment(["move"], ["move", "move"]))
        self.assertIsNone(packet_alignment(["move", "slot"], ["slot", "move"]))
        local = [{"type": "start", "me": 11}, {"type": "move_send", "ground": True, "reported_pos": [0, 4, 2]},
                 {"type": "slot_send", "slot": 3}]
        actual = [{"type": "move_begin", "player": 11, "ground": True},
                  {"type": "move_begin", "player": 11, "ground": True, "reported_pos": [0, 4, 2]},
                  {"type": "slot_begin", "player": 11, "slot": 3}]
        self.assertEqual(packet_pairs(local, actual, outbound=True),
                         (("move", local[1], actual[1]), ("slot", local[2], actual[2])))

    def test_raw_press_proxy_counts_a_press_without_an_outgoing_attack(self):
        rows = [{"type": "input", "tick": 7, "binding": "attack", "down": True},
                {"type": "input", "tick": 8, "binding": "attack", "down": False},
                {"type": "input", "tick": 8, "binding": "use", "down": False}]
        attacks, releases = client_input_edges(rows)
        row = dict(keys=KEYS, item=267, me=dict(headYaw=0, pitch=0, blocking=True))
        self.assertEqual(action(row, (), 17, "key", attack_edges=attacks[7]).attack_presses, 1)
        self.assertEqual(attacks[8], 0)
        self.assertEqual(releases, {8})

    def test_packet_probe_stops_when_movement_input_begins(self):
        rows = client(11, 0)
        rows.insert(2, dict(type="velocity", seq=2, id=11, raw=[0, 2886, 3200]))
        rows[-1] = {**rows[-1], "keys": {**KEYS, "w": True}}
        [(seq, samples)] = packet_trajectories(rows, 4)
        self.assertEqual((seq, len(samples)), (2, 1))
        self.assertFalse(samples[0][3])

    def test_trace_rejects_gaps_and_incomplete_sessions(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "server.jsonl")
            path.write_text('{"type":"start","schema":1,"seq":0,"elapsed_ns":0}\n', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "clean schema"):
                read_trace(path, 1, "shutdown")
            with path.open("a", encoding="utf-8") as stream:
                stream.write('{"type":"end","reason":"shutdown","seq":2,"elapsed_ns":1}\n')
            with self.assertRaisesRegex(ValueError, "invalid capture"):
                read_trace(path, 1, "shutdown")


if __name__ == "__main__":
    unittest.main()
