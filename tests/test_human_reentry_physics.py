import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from dataclasses import replace

from diagnostics.human_reentry import client_ticks, excursions, rounds
from learning.curriculum_env import Features
from learning.human_reentry import HumanReentry, HumanReentryLive, HumanReentryTimed, turn, wrap
from physics.damage import Weapon
from physics.duel import ClientState, Observation, OpponentView
from physics.movement import ClientMovement


def observation(gap, yaw=0., vy=-.0784, ground=True, blocking=False):
    motion = ClientMovement((0., 4., 0.), (0., vy, 0.), ground)
    return Observation(ClientState(motion, 20., Weapon.DIAMOND_SWORD, yaw, 0., blocking=blocking),
                       OpponentView((0., 4., gap), 180., 0., True, False, Weapon.DIAMOND_SWORD, False, 0))


class HumanReentryTest(unittest.TestCase):
    def test_yaw_widening_preserves_small_bins_and_pitch(self):
        prior = turn(0., 0., 17., 70., 27)
        for cap in (27, 45, 65, 90, 180):
            self.assertEqual(prior, turn(0., 0., 17., 70., cap))
            yaw, pitch = turn(0., 0., -180., 70., cap)
            self.assertLessEqual(abs(wrap(yaw)), cap)
            self.assertGreater(abs(wrap(yaw)), cap - .151)
            self.assertLessEqual(pitch, 10.8 + 1e-6)
        self.assertEqual(turn(0., 0., 181., 0., 45)[0], -45.)

    def test_jump_descending_targeted_tap_and_use(self):
        bot = HumanReentry()
        self.assertTrue(bot.act(observation(6.)).movement.jump)
        self.assertFalse(bot.act(observation(3.1, vy=.2, ground=False)).attack_presses)
        hit = bot.act(observation(2.8, vy=-.16, ground=False))
        self.assertEqual(hit.attack_presses, 1)
        self.assertFalse(hit.right_click.held)
        follow = bot.act(observation(2.8, vy=-.2, ground=False))
        self.assertTrue(follow.right_click.held)
        self.assertEqual(follow.attack_presses, 0)
        self.assertEqual(bot.act(observation(2.8, vy=-.22, ground=False, blocking=True)).attack_presses, 0)
        self.assertEqual(bot.act(observation(7., vy=-.24, ground=False)).attack_presses, 0)

    def test_exit_backpedals_until_yaw_points_away_and_returns(self):
        bot = HumanReentry(yaw_cap=65)
        bot.enter("exit")
        first = bot.act(observation(4.))
        self.assertTrue(first.movement.back)
        second = bot.act(observation(5., yaw=first.yaw))
        third = bot.act(observation(6., yaw=second.yaw))
        self.assertTrue(third.movement.forward)
        for _ in range(4):
            returned = bot.act(observation(9., yaw=third.yaw))
        self.assertEqual(bot.phase, "approach")
        self.assertTrue(returned.movement.sprint)

    def test_recent_outward_knockback_can_preserve_facing_on_exit(self):
        bot = HumanReentry()
        bot.enter("strike")
        bot.tick, bot.swing_start = 9, 6
        obs = observation(3.4, vy=-.13, ground=False)
        motion = replace(obs.own.movement, velocity=(0., -.13, -.4))
        bot.act(replace(obs, own=replace(obs.own, movement=motion, hurt_time=8)))
        self.assertEqual(bot.phase, "back")
        next_action = bot.act(obs)
        self.assertTrue(next_action.movement.back)
        self.assertEqual(next_action.yaw, 0.)

    def test_live_reentry_attacks_on_descent_then_holds_s_and_releases_use(self):
        bot = HumanReentryLive()
        self.assertTrue(bot.act(observation(6.)).movement.jump)
        self.assertEqual(bot.act(observation(2.9, vy=.2, ground=False)).attack_presses, 0)
        strike = bot.act(observation(2.8, vy=-.1, ground=False))
        self.assertEqual(strike.attack_presses, 1)
        self.assertTrue(strike.right_click.held)
        trade = bot.act(observation(2.9))
        self.assertTrue(trade.movement.back)
        self.assertTrue(trade.right_click.held)
        bot.act(observation(2.9))
        release = bot.act(observation(3.1, blocking=True))
        self.assertFalse(release.right_click.held)
        self.assertEqual(release.attack_presses, 0)

    def test_timed_reentry_adjusts_launch_and_preserves_attack_then_block(self):
        slow, closing = HumanReentryTimed(), HumanReentryTimed()
        slow.act(observation(6.6))
        closing.act(observation(7.9))
        self.assertFalse(slow.act(observation(6.6)).movement.jump)
        self.assertTrue(closing.act(observation(6.6)).movement.jump)
        self.assertEqual(closing.act(observation(2.8, vy=.2, ground=False)).attack_presses, 0)
        strike = closing.act(observation(2.8, vy=-.1, ground=False))
        self.assertEqual(strike.attack_presses, 1)
        self.assertEqual(strike.right_click.presses, 1)
        self.assertTrue(closing.act(observation(2.8, blocking=True)).movement.back)

    def test_hysteresis_preserves_brief_and_unfinished(self):
        gaps = (10, 4.2, 3.3, 4., 3.8, 3.4, 4.1, 4.3)
        self.assertEqual(list(excursions([{"gap": g} for g in gaps])),
                         [(3, 5, True), (6, 7, False)])

    def test_client_view_projects_w_away_and_s_toward(self):
        me = {"pos": [0, 4, 0], "yaw": 180}
        other = {"id": 2, "pos": [0, 4, 5]}
        row = dict(type="tick", seq=1, ms=1, tick=1, me=me, others=[other], motion=[0, 0, 0],
                   health=20, fall=0, keys=dict(w=True, a=False, s=False, d=False))
        self.assertAlmostEqual(client_ticks([row], 2)[0]["command_inward"], -1)
        row = {**row, "keys": dict(w=False, a=False, s=True, d=False)}
        self.assertAlmostEqual(client_ticks([row], 2)[0]["command_inward"], 1)

    def test_legacy_feature_alias_for_axis_aligned_long_approaches(self):
        def encoded(gap):
            base = observation(gap)
            relative_y = base.own.movement.eye_height - 1.5
            other = replace(base.opponent, feet=(0., relative_y + 4., gap))
            return Features().encode(replace(base, opponent=other))

        self.assertEqual(encoded(8.), encoded(10.))
        self.assertNotEqual(encoded(7.), encoded(8.))

    def test_cancelled_countdown_is_not_a_fight(self):
        aborted = dict(type="round_end", round=dict(round_id=1, result="aborted", duration_ms=0))
        with TemporaryDirectory() as folder:
            p = Path(folder, "capture.jsonl")
            rows = [dict(type="start"), aborted, dict(type="end")]
            p.write_text("".join(json.dumps(dict(row, seq=i, elapsed_ns=i)) + "\n" for i, row in enumerate(rows)))
            self.assertEqual(list(rounds(p)), [])
            rows[1]["round"]["result"] = "loss"
            p.write_text("".join(json.dumps(dict(row, seq=i, elapsed_ns=i)) + "\n" for i, row in enumerate(rows)))
            with self.assertRaisesRegex(ValueError, "unpaired"):
                list(rounds(p))
