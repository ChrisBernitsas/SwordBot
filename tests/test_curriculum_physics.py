import unittest
from dataclasses import replace

from learning.curriculum_env import FEATURES, HEADS, IDLE, Features, controls, reward_delta
from learning.pilot_env import scenario
from physics.duel import Duel, DuelAction, EndReason, Outcome, TargetingYaw
from physics.fixed_rule import FixedRuleOpponent
from physics.scheduler import DuelScheduler, TickClock
from test_duel_physics import PUNCH, player


class CurriculumTests(unittest.TestCase):
    def test_suspended_steps_match_callback_path(self):
        def setup():
            return DuelScheduler(Duel(player(0), player(2, yaw=180)),
                                 server_clock=TickClock(0, 10),
                                 client_clocks=(TickClock(2, 7), TickClock(3, 20)))

        regular, batched = setup(), setup()
        action_for = lambda side, tick: PUNCH if side == 0 and tick % 2 else DuelAction()
        for _ in range(8):
            reference = regular.step(action_for)
            exchange = batched.step_inputs()
            try:
                request = next(exchange)
                while True:
                    request = exchange.send(action_for(*request))
            except StopIteration as end:
                self.assertEqual(reference, end.value)
            self.assertEqual(regular.duel.server, batched.duel.server)
            self.assertEqual(regular.duel.clients, batched.duel.clients)

    def test_independent_controls_and_no_implicit_click(self):
        scheduler, _, _ = scenario(2, False, 75, TargetingYaw.BODY)
        obs = scheduler.observe(0)
        self.assertEqual(len(Features().encode(obs)), FEATURES)
        idle = controls(obs, IDLE)
        self.assertEqual(idle, DuelAction(yaw=idle.yaw, pitch=idle.pitch))
        action = controls(obs, (HEADS[0] - 1, 0, 2, 1, 1, 1, 1))
        self.assertAlmostEqual(action.yaw - obs.own.yaw, 27, places=4)
        self.assertAlmostEqual(action.pitch - obs.own.pitch, -10.8, places=5)
        self.assertTrue(action.movement.back and action.movement.right)
        self.assertFalse(action.movement.forward or action.movement.left)
        self.assertTrue(action.movement.jump and action.movement.sprint)
        self.assertEqual(action.attack_presses, 1)
        self.assertFalse(action.attack_held)

    def test_timeout_and_loss_equal_for_same_damage_dealt(self):
        loss, timeout, win = Outcome(EndReason.DEATH, 1), Outcome(EndReason.TIMEOUT, None), Outcome(EndReason.DEATH, 0)
        for health in (0, 5, 20):
            loss_return = reward_delta(5, 20, loss, 0, 0)
            timeout_return = reward_delta(5, 20 - health, timeout, 0, health)
            self.assertAlmostEqual(loss_return, timeout_return)
            self.assertLess(loss_return, reward_delta(20, 19, win, 0, 1))
        self.assertLess(reward_delta(0, 20, loss, 0, 0), reward_delta(1, 20, loss, 0, 0))

    def test_fixed_rule_uses_client_pick_and_local_hurt(self):
        scheduler = DuelScheduler(Duel(player(0), player(2, yaw=180)))
        observation = scheduler.observe(0)
        observation = replace(observation, own=replace(observation.own, hurt_time=8, head_yaw=90),
                              opponent=replace(observation.opponent, hurt_time=10))
        body = FixedRuleOpponent(4).act(observation)
        stock = FixedRuleOpponent(4, targeting=TargetingYaw.HEAD).act(observation)
        self.assertEqual((body.attack_presses, stock.attack_presses), (1, 0))
        self.assertTrue(body.movement.forward and body.movement.sprint and body.movement.jump)
        self.assertFalse(body.attack_held)
