from dataclasses import replace
import json
import unittest

import torch

from learning.action_study import FeedForward
from learning.bedwars_rollout import Historical, SIZES
from learning.bedwars_train import FEATURES as LEGACY_WIDTH
from learning.combat_migration import CompatibilityOpponent, ExpandedActor, legacy_history_choice, to_v2
from learning.combat_space import (ACTION_FIELDS, CURRENT_FIELDS, HISTORY_FIELDS, PITCH_COUNTS,
                                   YAW_COUNTS, CombatInput, CombatSpec, ClickBudget, decode)
from learning.curriculum_env import HEADS
from learning.four_rule_opponent import FourRuleOpponent
from physics.client_feedback import ArmAnimation, RemoteSwing
from physics.damage import Weapon
from physics.duel import Duel, DuelAction, DuelConfig, PlayerSetup, TargetingYaw
from physics.movement import ClientMovement, MovementInput
from physics.scheduler import (ArmSwing, DuelScheduler, HealthUpdate, Packet, PlayerMovementPacket, Stage,
                               VelocityUpdate)


def scheduler(*, enabled=True, gap=2., inbound=15_000_000):
    a = PlayerSetup(ClientMovement((0., 4., 0.), (0., -.0784, 0.), True), weapon=Weapon.IRON_SWORD)
    b = PlayerSetup(ClientMovement((0., 4., gap), (0., -.0784, 0.), True), yaw=180.)
    return DuelScheduler(Duel(a, b, config=DuelConfig(targeting_yaw=TargetingYaw.BODY)),
                         delay_ns=lambda p, _: 0 if p.to_server else inbound, client_feedback=enabled)


def idle(*, presses=0, yaw=0, pitch=0):
    return (YAW_COUNTS.index(yaw), PITCH_COUNTS.index(pitch), 0, 0, 0, 0, presses, 0, 0)


class CombatSpaceTests(unittest.TestCase):
    def test_manifest_limits_and_independent_controls(self):
        spec = CombatSpec()
        manifest = spec.manifest()
        self.assertEqual(manifest["schema"], "flat-bedwars-v2")
        self.assertEqual(CombatSpec.from_manifest(json.loads(json.dumps(manifest))), spec)
        with self.assertRaisesRegex(ValueError, "does not match"):
            CombatSpec.from_manifest({**manifest, "features": 99})
        self.assertEqual(len(manifest["head_sizes"]), len(ACTION_FIELDS))
        obs = scheduler().observe(0)
        picks = (0, len(PITCH_COUNTS) - 1, 2, 1, 1, 1, 3, 1, 2)
        result = decode(spec, replace(obs, own=replace(obs.own, pitch=35.)), picks)
        self.assertEqual((result.yaw, result.pitch, result.attack_presses), (-180., 90., 3))
        self.assertEqual(result.movement, MovementInput(back=True, right=True, jump=True, sprint=True, sneak=True))
        self.assertTrue(result.right_click.held)
        self.assertEqual(decode(spec, obs, idle(yaw=1, pitch=-1)).pitch, -0.15000000596046448)
        with self.assertRaisesRegex(ValueError, "cadence validation"):
            spec.check_training()
        CombatSpec(max_attack_presses=1).check_training()

    def test_wall_clock_rolling_limit_and_mask(self):
        spec = CombatSpec()
        budget = ClickBudget(spec)
        for i in range(10):
            budget.spend(50_000_000 * i, 3)
        self.assertEqual(budget.at(999_999_999)[0], 0)
        self.assertEqual(budget.at(1_000_000_000)[0], 3)
        budget.spend(1_000_000_000, 3)
        self.assertEqual(budget.at(1_000_000_000)[0], 0)  # catch-up decision, same frame
        with self.assertRaises(ValueError):
            budget.spend(1_000_000_000, 1)
        self.assertEqual(budget.at(1_050_000_000)[0], 3)
        inputs = CombatInput(CombatSpec(clicks_per_second=2))
        s = scheduler()
        self.assertEqual(inputs.observe(s.observe(0), s.feedback(0)).attack_mask, (True, True, True, False))
        with self.assertRaisesRegex(ValueError, "masked"):
            inputs.apply(idle(presses=3))
        self.assertEqual(inputs.apply(idle(presses=2)).attack_presses, 2)
        self.assertEqual(inputs.observe(s.observe(0), s.feedback(0)).attack_mask, (True, False, False, False))

    def test_distance_history_and_missing_latency(self):
        layout = CURRENT_FIELDS.index
        for width in (0, 10, 20, 40):
            spec = CombatSpec(history=width)
            a = CombatInput(spec)
            s = scheduler(gap=12.)
            obs, feedback = s.observe(0), s.feedback(0)
            before = a.observe(obs, feedback)
            self.assertEqual(len(before.values), spec.features)
            self.assertEqual(before.values[layout("horizontal_range_div4")], 3.)
            self.assertEqual(before.values[layout("local_rtt_known")], 0.)
            a.apply(idle(yaw=1200))
            after = a.observe(obs, replace(feedback, time_ns=100_000_000), latency_ms=(22., None))
            self.assertEqual(after.values[layout("local_rtt_s")], .022)
            self.assertEqual(after.values[layout("remote_rtt_known")], 0)
            if width:
                h = after.values[len(CURRENT_FIELDS):][:len(HISTORY_FIELDS)]
                self.assertEqual(h[:2], (1., .1))
                self.assertEqual(h[HISTORY_FIELDS.index("yaw_delta_div180")], 1.)

    def test_applied_swing_velocity_and_late_health_with_three_presses(self):
        s = scheduler()
        snapshots = []
        def action(player, tick, _):
            snapshots.append((player, tick, s.feedback(player), s.observe(player).own.movement))
            if player == 0 and tick == 0:
                return DuelAction(attack_presses=3)
            return DuelAction(movement=MovementInput(jump=player == 1 and tick == 1))
        first = s.step_observed(action)
        swings = [x for x in first.packets if x.stage is Stage.GENERATED and isinstance(x.packet.payload, RemoteSwing)]
        self.assertEqual(len(swings), 3)
        self.assertEqual([x.damage.accepted for x in first.server.attacks], [True, False, False])
        self.assertEqual(snapshots[1][2].swing_total, 0)
        self.assertEqual(snapshots[1][2].velocity_total, 0)
        self.assertTrue(any(isinstance(x.packet.payload, VelocityUpdate) for x in first.packets))
        second = s.step_observed(action)
        _, _, applied, pre_move = snapshots[3]
        self.assertEqual((applied.swing_total, applied.swing_frame, applied.velocity_total), (3, -1, 1))
        self.assertEqual(applied.velocity, pre_move.velocity)
        self.assertTrue(pre_move.on_ground)
        self.assertEqual(applied.damage_total, 7.)
        self.assertTrue(any(isinstance(x.packet.payload, HealthUpdate) for x in first.packets + second.packets))
        victim = next(row.state.movement for row in second.clients if row.player == 1)
        self.assertFalse(victim.on_ground)
        self.assertEqual(victim.jump_ticks, 10)
        self.assertGreater(victim.position[1], 4 + applied.velocity[1])

    def test_opt_in_feedback_does_not_change_combat(self):
        a, b = scheduler(enabled=False), scheduler()
        for i in range(24):
            def inputs(player, tick):
                return DuelAction(attack_presses=(2 if player == 0 and tick % 10 == 0 else 0),
                                  movement=MovementInput(forward=player == 1 and i % 6 < 2))
            old, new = a.step(inputs), b.step(inputs)
            self.assertEqual(old.server, new.server)
            self.assertEqual(old.clients, new.clients)
            self.assertEqual(a.observe(1), b.observe(1))
            if old.server.outcome:
                break

    def test_arm_progress_uses_ordered_movement_handlers(self):
        s = scheduler()
        # Three movement reports in one server tick must advance the existing arm three times.
        s._arm_server[0].frame = 0
        packets = [ArmSwing(), *(PlayerMovementPacket(True, None, None) for _ in range(3)), ArmSwing()]
        s._server_inbox.extend((i, Packet(0, True, payload)) for i, payload in enumerate(packets))
        s._events = []
        s._process_server(0)
        self.assertEqual(s._arm_server[0].frame, -1)
        self.assertEqual(sum(isinstance(e.packet.payload, RemoteSwing) for e in s._events), 1)

    def test_swing_half_duration_retrigger(self):
        arm = ArmAnimation()
        self.assertTrue(arm.swing())
        self.assertTrue(arm.swing())  # negative initial frame is an explicit mapped exception
        arm.tick()
        self.assertFalse(arm.swing())
        for _ in range(3):
            arm.tick()
        self.assertTrue(arm.swing())


class MigrationTests(unittest.TestCase):
    def test_four_rule_priority_and_independent_wrapper(self):
        model = FeedForward(SIZES, input_features=LEGACY_WIDTH)
        with torch.no_grad():
            for param in model.parameters():
                param.zero_()
            biases = model.logits.bias.split(SIZES)
            biases[3][1] = 1.
            biases[4][1] = 1.
        bot = FourRuleOpponent(model, 15, sampled=False)
        obs = scheduler().observe(0)
        hurting = replace(obs.own, hurt_time=8)
        foe_hurt = replace(obs.opponent, hurt_time=6)
        self.assertFalse(bot.act(replace(obs, own=hurting, opponent=foe_hurt)).movement.jump)
        self.assertTrue(bot.act(replace(obs, opponent=foe_hurt)).right_click.held)
        self.assertEqual(bot.act(obs).attack_presses, 1)
        self.assertFalse(bot.act(replace(obs, opponent=replace(obs.opponent, feet=(0., 4., 4.)))).movement.right)
        self.assertTrue(bot.act(replace(obs, opponent=replace(obs.opponent, feet=(0., 4., 8.)))).movement.right)

    def test_decode_and_sampling_parity_and_masked_logits(self):
        torch.manual_seed(941)
        for heads, width in ((HEADS, 38), (SIZES, LEGACY_WIDTH)):
            model = FeedForward(heads, input_features=width, temperatures=(1.,) * len(heads)).eval()
            for sampled in (False, True):
                a, b = Historical(model, 737, sampled=sampled), CompatibilityOpponent(model, 737, sampled=sampled)
                s = scheduler()
                for _ in range(20):
                    s.step_observed(lambda p, t, o: DuelAction(movement=MovementInput(left=True, jump=t % 12 == 0)))
                    obs = s.observe(0)
                    legacy = a.act(obs)
                    actual = b.act(obs, s.feedback(0))
                    if heads == HEADS:
                        self.assertEqual(actual, replace(legacy, right_click=actual.right_click))
                        self.assertFalse(actual.right_click.held)
                    else:
                        self.assertEqual(actual, legacy)
            spec = CombatSpec(max_attack_presses=1, history=0)
            actor = ExpandedActor(spec, model)
            old = torch.randn(3, width)
            visible = torch.randn(3, spec.features)
            mask = torch.ones(3, 2, dtype=torch.bool)
            result, _ = actor(visible, mask, legacy=old)
            for h, prior in enumerate(model(old, None)[0].split(heads, -1)):
                indices = [to_v2(heads, tuple(j if i == h else 0 for i in range(len(heads))))[h]
                           for j in range(heads[h])]
                torch.testing.assert_close(result[h][:, indices], prior, rtol=0., atol=0.)
                torch.testing.assert_close(result[h][:, indices].softmax(-1), prior.softmax(-1), rtol=0., atol=0.)
            self.assertEqual(legacy_history_choice(heads, to_v2(heads, (0,) * len(heads))), (0,) * len(heads))
            opened, _ = actor(visible, mask, legacy=old, unlock=True)
            self.assertTrue(torch.isfinite(opened[0]).all())
