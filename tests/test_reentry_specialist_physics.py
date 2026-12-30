from dataclasses import replace
from types import SimpleNamespace
import unittest

from learning.reentry_specialist import CappedScript, ReentryParameters, ReentrySpecialist
from physics.duel import Duel, DuelAction, PlayerSetup
from physics.movement import ClientMovement
from physics.item_use import RightClick


def observe(gap, *, airborne=False):
    height = 4.35 if airborne else 4.
    local = PlayerSetup(ClientMovement((0.,height,0.),(0.,-.2,0.),not airborne))
    remote = PlayerSetup(ClientMovement((0.,4.,gap),(0.,0.,0.),True),yaw=180.)
    duel = Duel(local,remote)
    return duel.observe(0)


class ReentrySpecialistTest(unittest.TestCase):
    def test_descent_attack_use_backstep(self):
        agent = ReentrySpecialist(3)
        approach = agent.act(observe(4.7))
        self.assertTrue(approach.movement.jump and approach.movement.sprint)
        self.assertEqual(approach.attack_presses,0)
        self.assertEqual(agent.phase,"leap")
        denied = agent.act(observe(2.7,airborne=True),click_available=False)
        self.assertEqual(denied.attack_presses,0)
        strike = agent.act(observe(2.7,airborne=True))
        self.assertEqual(strike.attack_presses,1)
        self.assertEqual(strike.right_click.presses,1)
        self.assertEqual(agent.phase,"exchange")
        post = agent.act(observe(2.7))
        self.assertTrue(post.movement.back)
        self.assertFalse(post.movement.sprint)
        self.assertEqual(post.attack_presses,0)

    def test_exit_modes_and_velocity_gate(self):
        for mode in ("run","back"):
            p = ReentryParameters(exit=mode,trade_ticks=1,jump_reset=True,block_ticks=0)
            agent = ReentrySpecialist(4,p)
            agent.enter("exchange")
            action = agent.act(observe(3.3))
            self.assertEqual(agent.phase,mode)
            self.assertFalse(action.movement.jump)
        agent = ReentrySpecialist(4,replace(p,exit="back"))
        agent.enter("back")
        self.assertTrue(agent.act(observe(3.3),received_velocity=True).movement.jump)
        self.assertFalse(agent.act(observe(3.3,airborne=True),received_velocity=True).movement.jump)

    def test_takeoff_delay_and_recorded_clock_intervals(self):
        from learning.reentry_counterfactual import tick_clock

        agent = ReentrySpecialist(3,ReentryParameters(launch_wait=2))
        self.assertFalse(agent.act(observe(4.7)).movement.jump)
        self.assertFalse(agent.act(observe(4.7)).movement.jump)
        self.assertTrue(agent.act(observe(4.7)).movement.jump)
        clock = tick_clock([7_000_000,56_000_000,108_000_000])
        self.assertEqual(clock.phase_ns,7_000_000)
        self.assertEqual([clock.interval_after(i) for i in range(3)],[49_000_000,52_000_000,50_000_000])

    def test_capped_script_counts_on_receipt_clock(self):
        class AlwaysTap:
            phase = "test"

            def act(self,_):
                return DuelAction(attack_presses=1, right_click=RightClick())

        capped = CappedScript(AlwaysTap(),6)
        for step,expected in enumerate((1,1,1,1,1,1,0,0)):
            capped.encode(None,SimpleNamespace(time_ns=step*50_000_000,velocity_total=0))
            self.assertEqual(capped.act(None).attack_presses,expected)
        capped.encode(None,SimpleNamespace(time_ns=1_000_000_000,velocity_total=1))
        self.assertEqual(capped.act(None).attack_presses,1)
