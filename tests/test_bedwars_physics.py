import unittest
from dataclasses import replace

from learning.bedwars_space import BedwarsFeatures, IDLE_ACTION, OBSERVATION_SIZE, decode, head_sizes
from learning.curriculum_env import Match, controls
from learning.pilot_env import LoadoutOptions, scenario
from physics.damage import HitKind, PlayerDamageState, Weapon
from physics.duel import AttackIntent, Duel, DuelAction, TargetingYaw
from physics.equipment import Armor, ArmorMaterial, BEDWARS_ARMOR, FULL_DIAMOND
from physics.item_use import RightClick
from physics.movement import FlatGround, MovementInput, step_movement
from physics.scheduler import (
    ArmSwing, DuelScheduler, Packet, PlayerMovementPacket, SelectedStackReplacement, SneakAction, SprintAction,
    Stage, SwordUse,
)
from physics.timing import MS_NS, LinkTiming
from test_duel_physics import PUNCH, player


IRON = Weapon.IRON_SWORD


def generated(frame, player_id):
    return [e.packet.payload for e in frame.packets if e.stage is Stage.GENERATED
            and e.packet.player == player_id and e.packet.to_server]


class BedwarsActionTests(unittest.TestCase):
    def test_on_air_tap_can_block_without_sending_attack(self):
        sim = DuelScheduler(Duel(player(0, weapon=IRON), player(4, yaw=180)))
        frame = sim.step(lambda p, t: replace(PUNCH, right_click=RightClick(1, True)) if p == 0 else DuelAction())
        self.assertEqual(generated(frame, 0)[:2], [ArmSwing(), SwordUse(True)])
        self.assertFalse(frame.server.attacks)

    def test_applied_stack_replacement_ends_use_after_click_dispatch_without_release(self):
        duel = Duel(player(0, weapon=IRON), player(2, yaw=180))
        sim = DuelScheduler(duel)
        first = replace(PUNCH, right_click=RightClick(1, True))
        began = sim.step(lambda p, t: first if p == 0 else DuelAction())
        sim._send(Packet(0, False, SelectedStackReplacement()), began.time_ns)
        held = replace(PUNCH, right_click=RightClick(held=True))
        frame = sim.step(lambda p, t: held if p == 0 else DuelAction())
        self.assertEqual(generated(frame, 0), [PlayerMovementPacket(True, None, None)])
        self.assertFalse(duel.clients[0].blocking)
        self.assertTrue(duel.server[0].damage.blocking)
        for _ in range(2):
            frame = sim.step(lambda p, t: DuelAction(right_click=RightClick(held=True)) if p == 0 else DuelAction())
            self.assertNotIn(SwordUse(True), generated(frame, 0))
        frame = sim.step(lambda p, t: DuelAction(right_click=RightClick(held=True)) if p == 0 else DuelAction())
        self.assertEqual(generated(frame, 0)[0], SwordUse(True))
        self.assertTrue(duel.clients[0].blocking)

    def test_attack_then_block_and_release_tick_drain_both_click_queues(self):
        duel = Duel(player(0, weapon=IRON), player(2, yaw=180))
        sim = DuelScheduler(duel)
        first = replace(PUNCH, right_click=RightClick(1, True))
        frame = sim.step(lambda p, t: first if p == 0 else DuelAction())
        self.assertEqual(generated(frame, 0)[:3], [ArmSwing(), AttackIntent(0, 1), SwordUse(True)])
        self.assertTrue(frame.server.attacks[0].damage.accepted)
        self.assertTrue(duel.server[0].damage.blocking)

        release = replace(PUNCH, attack_presses=2, right_click=RightClick(1))
        frame = sim.step(lambda p, t: release if p == 0 else DuelAction())
        self.assertEqual(generated(frame, 0)[0], SwordUse(False))
        self.assertFalse(any(isinstance(packet, (AttackIntent, ArmSwing, SwordUse)) for packet in generated(frame, 0)[1:]))
        self.assertFalse(duel.clients[0].blocking)
        frame = sim.step(lambda p, t: PUNCH if p == 0 else DuelAction())
        self.assertTrue(frame.server.attacks[0].admitted)

    def test_hold_retry_ticks_and_press_bypass_cooldown(self):
        for explicit_press, expected in ((False, [0, 4]), (True, [0, 2])):
            sim = DuelScheduler(Duel(player(0, weapon=IRON), player(4, yaw=180)))
            actions = [RightClick(1), RightClick(), RightClick(int(explicit_press), True),
                       RightClick(held=True), RightClick(held=True)]
            starts = []
            for tick in range(5):
                frame = sim.step(lambda p, t: DuelAction(right_click=actions[t]) if p == 0 else DuelAction())
                if SwordUse(True) in generated(frame, 0):
                    starts.append(tick)
            self.assertEqual(starts, expected)

    def test_empty_hand_and_multiple_right_presses(self):
        for weapon, starts in ((Weapon.EMPTY_HAND, 0), (IRON, 2)):
            duel = Duel(player(0, weapon=weapon), player(5))
            frame = DuelScheduler(duel).step(
                lambda p, t: DuelAction(right_click=RightClick(2, True)) if p == 0 else DuelAction())
            self.assertEqual(generated(frame, 0).count(SwordUse(True)), starts)
            self.assertEqual(duel.clients[0].right_click_delay, 4)
            self.assertEqual(duel.clients[0].blocking, bool(starts))

    def test_sneak_axes_sprint_and_jump_stay_independent(self):
        state = player(0).movement
        ground = FlatGround(4)
        for sneak, use, expected in ((False, False, .098), (True, False, .0294),
                                     (False, True, .0196), (True, True, .00588)):
            moved = step_movement(state, MovementInput(forward=True, sneak=sneak), ground, yaw=0, using_item=use)
            self.assertAlmostEqual(moved.position[2], expected)
        sneak_jump = step_movement(replace(state, sprint_ticks=10),
                                   MovementInput(forward=True, jump=True, sneak=True, sprint=True), ground, yaw=0)
        self.assertAlmostEqual(sneak_jump.position[1], 4.42)
        self.assertAlmostEqual(sneak_jump.position[2], .0294)
        self.assertTrue(sneak_jump.sneaking)
        self.assertFalse(sneak_jump.sprinting)

    def test_sneak_uses_previous_living_tick_for_aim_and_transports_flags(self):
        target = player(2)
        target = replace(target, movement=replace(target.movement, position=(0, 5.65625, 2), on_ground=False))
        for sneaking in (False, True):
            start = player(0)
            start = replace(start, movement=replace(start.movement, sneaking=sneaking))
            sim = DuelScheduler(Duel(start, target))
            action = replace(PUNCH, movement=MovementInput(sneak=not sneaking))
            frame = sim.step(lambda p, t: action if p == 0 else DuelAction())
            self.assertEqual(bool(frame.server.attacks), not sneaking)
            self.assertEqual(generated(frame, 0)[-2], SneakAction(not sneaking))

        start = player(0)
        start = replace(start, movement=replace(start.movement, sprint_ticks=20))
        duel = Duel(start, player(5))
        sim = DuelScheduler(duel, links=(LinkTiming(55 * MS_NS), LinkTiming(inbound_ns=55 * MS_NS)))
        action = DuelAction(MovementInput(forward=True, sprint=True, sneak=True))
        frame = sim.step(lambda p, t: action if p == 0 else DuelAction())
        self.assertEqual([type(p) for p in generated(frame, 0)], [SprintAction, SneakAction, PlayerMovementPacket])
        self.assertTrue(sim.observe(0).own.movement.sneaking)
        self.assertFalse(duel.server[0].sneaking)
        for _ in range(2):
            sim.step(lambda p, t: action if p == 0 else DuelAction())
        self.assertTrue(duel.server[0].sneaking)
        self.assertFalse(sim.observe(1).opponent.sneaking)
        for _ in range(2):
            sim.step(lambda p, t: action if p == 0 else DuelAction())
        self.assertTrue(sim.observe(1).opponent.sneaking)

    def test_block_reduces_fresh_and_override_damage_before_armor(self):
        profile = Armor(ArmorMaterial.LEATHER, ArmorMaterial.LEATHER, ArmorMaterial.IRON, ArmorMaterial.IRON)
        defender = replace(player(2, yaw=180, weapon=IRON), armor=profile)
        attacker = player(0, weapon=IRON)
        for resistance, prior, expected, applied in ((0, 0, HitKind.FRESH, 4 * .56),
                                                     (18, 7, HitKind.REJECTED, 0),
                                                     (18, 1, HitKind.ADDITIONAL, 3.5 * .56)):
            start = replace(defender, damage=PlayerDamageState(hurt_resistant_time=resistance, last_damage=prior))
            duel = Duel(start, attacker)
            frame = DuelScheduler(duel).step(
                lambda p, t: DuelAction(right_click=RightClick(1, True)) if p == 0
                else replace(PUNCH, yaw=0, pitch=0))
            hit, = frame.server.attacks
            self.assertIs(hit.damage.kind, expected)
            self.assertEqual(hit.damage.incoming_damage, 7)
            self.assertAlmostEqual(hit.damage.applied_damage, applied)
            self.assertEqual(hit.velocity is not None, expected is HitKind.FRESH)

    def test_local_block_does_not_mitigate_until_server_processes_use(self):
        for outbound, expected in ((0, 4), (55 * MS_NS, 7)):
            with self.subTest(outbound=outbound):
                duel = Duel(player(0, yaw=180, weapon=IRON), player(-2, weapon=IRON))
                sim = DuelScheduler(duel, links=(LinkTiming(outbound), LinkTiming()))
                frame = sim.step(lambda p, t: PUNCH if p else DuelAction(right_click=RightClick(1, True)))
                self.assertTrue(duel.clients[0].blocking)
                self.assertEqual(frame.server.attacks[0].damage.applied_damage, expected)
                self.assertEqual(duel.server[0].damage.blocking, not outbound)


class BedwarsLoadoutTests(unittest.TestCase):
    def test_seeded_role_loadouts_mirror_and_health_reporting_starts_at_zero_damage(self):
        self.assertEqual(FULL_DIAMOND.points, 20)
        self.assertEqual([armor.points for armor in BEDWARS_ARMOR],
                         [7, 7, 8, 9, 9, 9, 10, 11, 10, 10, 11, 12, 11, 11, 12, 13])
        opts = (LoadoutOptions(BEDWARS_ARMOR, (8., 12.), IRON), LoadoutOptions(BEDWARS_ARMOR, (15., 18.)))
        base, *_ = scenario(42, False, 0, TargetingYaw.BODY, loadouts=opts)
        flipped, *_ = scenario(42, True, 0, TargetingYaw.BODY, loadouts=opts)
        self.assertEqual(base.duel.server, flipped.duel.server[::-1])
        self.assertNotEqual(base.duel.server[0].armor, base.duel.server[1].armor)
        self.assertEqual(base.observe(0).own.armor, base.duel.server[0].armor)
        self.assertEqual(base.observe(0).opponent.armor, base.duel.server[1].armor)
        self.assertFalse(hasattr(base.observe(0).opponent, "health"))
        self.assertFalse(hasattr(base.observe(0).opponent, "armor_points"))
        match = Match(base, 0, lambda o: DuelAction(), 1)
        match.finish_tick(base.step(lambda p, t: DuelAction()), shaping=False)
        self.assertEqual((match.dealt, match.received), (0, 0))

    def test_expanded_policy_preserves_original_decisions_and_optional_cadence(self):
        duel = Duel(player(0), player(2))
        observation = DuelScheduler(duel).observe(0)
        self.assertEqual(head_sizes()[6], 2)
        choices = (7, 4, 2, 1, 1, 1, 2, 1, 3)
        with self.assertRaises(ValueError):
            decode(observation, choices)
        action = decode(observation, choices, max_attack_presses=2)
        original = controls(observation, choices[:7])
        self.assertEqual(action, replace(original, movement=replace(original.movement, sneak=True),
                                         right_click=RightClick(1)))
        encoder = BedwarsFeatures()
        encoder.record(IDLE_ACTION)
        self.assertEqual(len(encoder.encode(observation)), OBSERVATION_SIZE)
        full = replace(observation, opponent=replace(observation.opponent, armor=FULL_DIAMOND))
        self.assertNotEqual(BedwarsFeatures().encode(observation), BedwarsFeatures().encode(full))

    def test_expanded_network_runs_one_action_through_the_scheduler(self):
        try:
            import torch
        except ImportError:
            self.skipTest("Torch optional")
        from learning.action_study import FeedForward

        sim = DuelScheduler(Duel(player(0, weapon=IRON), player(2)))
        features = BedwarsFeatures()
        heads = head_sizes(max_attack_presses=2)
        network = FeedForward(heads, input_features=OBSERVATION_SIZE)
        choices = (4, 3, 1, 0, 0, 1, 2, 1, 2)
        with torch.no_grad():
            network.logits.weight.zero_()
            for bias, choice in zip(network.logits.bias.split(heads), choices):
                bias.fill_(-1)
                bias[choice] = 1

        def act(p, tick, observation):
            if p != 0:
                return DuelAction()
            with torch.no_grad():
                logits, _, _ = network(torch.tensor(features.encode(observation)), None)
            selected = tuple(int(head.argmax()) for head in logits.split(heads))
            self.assertEqual(selected, choices)
            features.record(selected)
            return decode(observation, selected, max_attack_presses=2)

        frame = sim.step_observed(act)
        self.assertEqual([event.damage.kind for event in frame.server.attacks], [HitKind.FRESH, HitKind.REJECTED])
        self.assertTrue(sim.duel.clients[0].blocking and sim.duel.clients[0].movement.sneaking)
