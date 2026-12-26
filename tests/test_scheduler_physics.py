import random
import unittest
from dataclasses import replace

from physics.damage import HitKind, Weapon
from physics.duel import AttackEvent, AttackIntent, Duel, DuelAction, MovementReport
from physics.movement import MovementInput
from physics.scheduler import (
    ArmSwing, DuelScheduler, HealthUpdate, HurtUpdate, PlayerMovementPacket, SelectWeapon,
    Stage, SwordUse, TickClock, VelocityUpdate, WalkingReports,
)
from test_duel_physics import PUNCH, player


def idle(player_id, tick):
    return DuelAction()


class SchedulerTests(unittest.TestCase):
    def test_clock_burst_interleaves_attack_and_movement(self):
        duel = Duel(player(0, yaw=0), player(2, yaw=180))
        scheduler = DuelScheduler(
            duel, server_clock=TickClock(5, 10),
            client_clocks=(TickClock(1, 20, (4,)), TickClock(3, 20)),
        )
        first = scheduler.step(lambda p, tick: PUNCH if p == 1 else idle(p, tick))
        move, hit, other_move, second_move = first.server.events
        self.assertEqual([move.player, other_move.player, second_move.player], [0, 1, 0])
        self.assertIsInstance(hit, AttackEvent)
        self.assertEqual(hit.intent, AttackIntent(1, 0))
        self.assertEqual(duel.server[0].damage.hurt_resistant_time, 19)
        self.assertEqual(duel.clients[0].movement.position, (0, 4, 0))
        self.assertEqual([(c.player, c.time_ns) for c in first.clients], [(0, 1), (1, 3), (0, 5)])
        empty = scheduler.step(idle)
        self.assertEqual(empty.clients, ())
        self.assertEqual(empty.server.events, ())
        self.assertEqual(duel.server[0].damage.hurt_resistant_time, 18)

    def test_fifo_delivery_and_client_application_have_distinct_boundaries(self):
        duel = Duel(player(0), player(2, yaw=180))
        scheduler = DuelScheduler(
            duel, server_clock=TickClock(0, 10),
            client_clocks=(TickClock(0, 20), TickClock(2, 10)),
            delay_ns=lambda packet, now: 8 if isinstance(packet.payload, AttackIntent) else 0,
        )
        first = scheduler.step(lambda p, t: PUNCH if p == 0 else idle(p, t))
        second = scheduler.step(idle)
        self.assertEqual(first.server.events, ())
        self.assertEqual([e.player for e in second.server.reports], [1, 0])
        self.assertEqual(second.server.events[1], second.server.attacks[0])
        self.assertEqual(duel.server[1].damage.health, 19)
        self.assertEqual(duel.clients[1].health, 20)
        self.assertEqual(duel.clients[1].movement.position[2], 2)
        third = scheduler.step(idle)
        self.assertGreater(duel.clients[1].movement.position[2], 2)
        self.assertEqual(duel.clients[1].health, 20)
        fourth = scheduler.step(idle)
        self.assertEqual(duel.clients[1].health, 19)
        events = (*first.packets, *second.packets, *third.packets, *fourth.packets)
        for packet_type, expected in (
            (AttackIntent, [(Stage.GENERATED, 0), (Stage.DELIVERED, 8), (Stage.PROCESSED, 10)]),
            (VelocityUpdate, [(Stage.GENERATED, 10), (Stage.DELIVERED, 10), (Stage.APPLIED, 12)]),
            (HurtUpdate, [(Stage.GENERATED, 10), (Stage.DELIVERED, 10), (Stage.APPLIED, 12)]),
            (HealthUpdate, [(Stage.GENERATED, 20), (Stage.DELIVERED, 20), (Stage.APPLIED, 22)]),
        ):
            self.assertEqual([(e.stage, e.time_ns) for e in events if isinstance(e.packet.payload, packet_type)],
                             expected)
        due = [e for e in second.packets if e.stage is Stage.DELIVERED and e.time_ns == 8]
        self.assertEqual([type(e.packet.payload) for e in due], [AttackIntent, PlayerMovementPacket])

    def test_targeting_uses_applied_opponent_snapshot(self):
        duel = Duel(player(0), player(3.5, yaw=180))
        scheduler = DuelScheduler(duel, mapped_client=False, delay_ns=lambda packet, now: 0 if packet.to_server else 75_000_000)
        approach = DuelAction(movement=MovementInput(forward=True, sprint=True))
        scheduler.step(lambda p, t: approach if p else idle(p, t))
        self.assertLess(duel.server[1].feet[2], 3.4)
        self.assertEqual(scheduler.observe(0).opponent.feet[2], 3.5)
        self.assertEqual(scheduler.step(lambda p, t: approach if p else PUNCH).server.attacks, ())
        result = scheduler.step(lambda p, t: approach if p else PUNCH)
        self.assertTrue(result.server.attacks[0].admitted)
        self.assertLess(scheduler.observe(0).opponent.feet[2], 3.4)

    def test_same_tick_c09_does_not_refresh_attack_attribute(self):
        duel = Duel(player(0), player(1.5, yaw=180))
        scheduler = DuelScheduler(duel)
        scheduler.step(lambda p, t: PUNCH if p == 0 else idle(p, t))
        quick = scheduler.step(lambda p, t: replace(PUNCH, weapon=Weapon.IRON_SWORD) if p == 0 else idle(p, t))
        processed = [type(e.packet.payload) for e in quick.packets if e.stage is Stage.PROCESSED]
        self.assertEqual(processed[:4], [ArmSwing, SelectWeapon, AttackIntent, PlayerMovementPacket])
        self.assertIs(quick.server.attacks[0].damage.kind, HitKind.REJECTED)
        self.assertEqual(quick.server.attacks[0].damage.incoming_damage, 1)
        self.assertEqual(duel.server[0].attack_attribute, 7)

    def test_sprint_override_generates_no_second_velocity_or_hurt(self):
        duel = Duel(player(0), player(1.4, yaw=180))
        scheduler = DuelScheduler(duel)
        sprint = DuelAction(movement=MovementInput(forward=True, sprint=True))
        for act in (replace(sprint, attack_presses=1), replace(sprint, weapon=Weapon.IRON_SWORD), sprint):
            scheduler.step(lambda p, t: act if p == 0 else idle(p, t))
        override = scheduler.step(lambda p, t: replace(sprint, attack_presses=1) if p == 0 else idle(p, t))
        hit = override.server.attacks[0]
        self.assertIs(hit.damage.kind, HitKind.ADDITIONAL)
        self.assertTrue(hit.damage.sprint_bonus)
        self.assertEqual(duel.server[1].damage.health, 13)
        self.assertNotEqual(duel.server[1].velocity[2], 0)
        self.assertFalse(any(e.stage is Stage.GENERATED and isinstance(e.packet.payload, (HurtUpdate, VelocityUpdate))
                             for e in override.packets))

    def test_use_and_release_take_effect_at_server_delivery(self):
        duel = Duel(player(0, weapon=Weapon.IRON_SWORD), player(2, yaw=180, weapon=Weapon.IRON_SWORD))
        scheduler = DuelScheduler(duel, delay_ns=lambda packet, now: 1 if isinstance(packet.payload, SwordUse) else 0)
        first = scheduler.step(lambda p, t: PUNCH if p else DuelAction(block=True))
        self.assertTrue(duel.clients[0].blocking)
        self.assertFalse(duel.server[0].damage.blocking)
        self.assertEqual(first.server.attacks[0].damage.applied_damage, 7)
        scheduler.step(idle)
        self.assertFalse(duel.clients[0].blocking)
        self.assertTrue(duel.server[0].damage.blocking)
        scheduler.step(idle)
        self.assertFalse(duel.server[0].damage.blocking)

    def test_held_use_sample_can_clear_before_explicit_release(self):
        duel = Duel(player(0, weapon=Weapon.IRON_SWORD), player(2, yaw=180, weapon=Weapon.IRON_SWORD))
        scheduler = DuelScheduler(duel)
        scheduler.step(lambda p, t: idle(p, t) if p else DuelAction(block=True))
        held = scheduler.step(lambda p, t: PUNCH if p else DuelAction(use_released=False))
        self.assertEqual(held.server.attacks[0].damage.applied_damage, 4)
        self.assertTrue(duel.clients[0].blocking)
        self.assertFalse(any(isinstance(e.packet.payload, SwordUse) for e in held.packets))
        released = scheduler.step(lambda p, t: idle(p, t) if p else DuelAction(use_released=True))
        self.assertFalse(duel.server[0].damage.blocking)
        self.assertEqual([e.packet.payload.active for e in released.packets
                          if e.stage is Stage.PROCESSED and isinstance(e.packet.payload, SwordUse)], [False])

    def test_queued_report_can_send_zero_health_after_lethal_override(self):
        duel = Duel(player(0), player(1.5, yaw=180, health=5))
        scheduler = DuelScheduler(duel)
        scheduler.step(lambda p, t: idle(p, t) if p else PUNCH)
        scheduler.step(lambda p, t: idle(p, t) if p else DuelAction(weapon=Weapon.IRON_SWORD))
        scheduler.step(idle)
        lethal = scheduler.step(lambda p, t: idle(p, t) if p else PUNCH)
        self.assertIs(lethal.server.attacks[0].damage.kind, HitKind.ADDITIONAL)
        self.assertEqual(lethal.server.outcome.winner, 0)
        self.assertEqual([r.player for r in lethal.server.reports], [0, 1])
        self.assertEqual([e.packet.payload.health for e in lethal.packets
                          if e.stage is Stage.GENERATED and isinstance(e.packet.payload, HealthUpdate)], [0])
        self.assertFalse(any(isinstance(e.packet.payload, VelocityUpdate) for e in lethal.packets))

    def test_c03_partial_fields_and_periodic_position(self):
        reporter = WalkingReports((0, 4, 0), (0, 0))
        small = MovementReport(0, (0.029, 4, 0), True, 0, 0, None)
        for _ in range(20):
            self.assertEqual(reporter.packet_for(small), PlayerMovementPacket(True, None, None))
        self.assertEqual(reporter.packet_for(small), PlayerMovementPacket(True, small.feet, None))
        turned = replace(small, yaw=180)
        self.assertEqual(reporter.packet_for(turned), PlayerMovementPacket(True, None, (180, 0)))
        moved = replace(turned, feet=(0.06, 4, 0), pitch=-5)
        self.assertEqual(reporter.packet_for(moved), PlayerMovementPacket(True, moved.feet, (180, -5)))

    def test_seeded_delay_callback_reproduces_packet_stages(self):
        def run():
            rng = random.Random(12)
            scheduler = DuelScheduler(Duel(player(0), player(2, yaw=180)),
                                      delay_ns=lambda packet, now: rng.randrange(100_000_000))
            return [scheduler.step(lambda p, t: PUNCH if (p + t) % 3 == 0 else idle(p, t)) for _ in range(12)]

        self.assertEqual(run(), run())
        with self.assertRaises(ValueError):
            TickClock(period_ns=0)
        with self.assertRaises(ValueError):
            TickClock(intervals_ns=(0,))


if __name__ == "__main__":
    unittest.main()
