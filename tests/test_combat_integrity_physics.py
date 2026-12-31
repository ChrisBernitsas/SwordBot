import unittest
from pathlib import Path
import tempfile

from diagnostics.combat_integrity import align_outbound, managed_events, predict
from physics.movement import MovementInput


class CombatIntegrityTests(unittest.TestCase):
    def test_late_outbound_writes_match_only_the_same_movement(self):
        end = dict(type="tick", seq=2, me={"pos": [1, 4, 0]})
        attack = dict(type="attack", seq=3)
        velocity = dict(type="velocity", seq=4)
        next_start = dict(type="tick_start", seq=6)
        matched = dict(type="move_send", seq=5, reported_pos=[1, 4, 0])
        wrong = dict(matched, reported_pos=[2, 4, 0])
        self.assertEqual(list(align_outbound([end, attack, velocity, matched, next_start])),
                         [attack, matched, end, velocity, next_start])
        self.assertEqual(list(align_outbound([end, attack, velocity, wrong, next_start])),
                         [end, attack, velocity, wrong, next_start])

    def test_sprint_attack_clears_ground_acceleration_with_key_released(self):
        start = dict(jump_state=dict(position=[0, 4, 0], motion=[0, -.0784, .1], ground=True),
                     own_sprint_timer=600, own_sprint=True, own_move_speed=.13)
        # Vanilla carries .1 * .6 and adds normal .1 * .98, not sprint .13 * .98.
        end = dict(pos=[0, 4, .158], yaw=0)
        self.assertLess(predict(start, end, MovementInput(forward=True), [True], False, None)[0], .00001)
        self.assertGreater(predict(start, end, MovementInput(forward=True), [], False, None)[0], .02)

    def test_disconnect_end_can_be_clean_but_missing_end_cannot(self):
        start = '{"type":"start","schema":2,"seq":0,"elapsed_ns":0}\n'
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "client.jsonl"
            clean = start + '{"type":"end","seq":1,"elapsed_ns":5,"reason":"player_or_connection_changed"}\n'
            path.write_text(clean)
            self.assertEqual(len(list(managed_events(path))), 2)
            path.write_text(clean + '{"type":')
            with self.assertRaises(ValueError):
                list(managed_events(path))
            path.write_text(start)
            with self.assertRaises(ValueError):
                list(managed_events(path))
