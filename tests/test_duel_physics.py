import unittest
from dataclasses import replace

from physics.damage import HitKind, PlayerDamageState, Weapon
from physics.duel import AttackIntent, Duel, DuelAction, DuelConfig, EndReason, PlayerSetup
from physics.knockback import decode_velocity_packet
from physics.movement import ClientMovement, FlatGround, MovementInput, apply_velocity_packet, step_movement


def player(z, *, yaw=0.0, health=20, armor=0, weapon=Weapon.EMPTY_HAND):
    return PlayerSetup(
        ClientMovement((0, 4, z), (0, -0.0784, 0), True),
        PlayerDamageState(health=health, armor_points=armor),
        weapon=weapon, yaw=yaw,
    )


PUNCH = DuelAction(attack_presses=1)


class DuelTests(unittest.TestCase):
    def test_simultaneous_nonlethal_attempts_both_apply_in_id_order(self):
        duel = Duel(player(0), player(2, yaw=180))
        tick = duel.step(PUNCH, PUNCH)
        self.assertEqual(tuple(event.intent for event in tick.attacks), (AttackIntent(0, 1), AttackIntent(1, 0)))
        self.assertEqual(tuple(event.velocity.wire for event in tick.attacks),
                         ((0, 2886, 3200), (0, 2886, -3200)))
        self.assertEqual(tuple(state.damage.health for state in duel.server), (19, 19))
        self.assertEqual(tuple(state.health for state in duel.clients), (19, 19))
        self.assertEqual(tuple(state.damage.hurt_resistant_time for state in duel.server), (20, 20))
        self.assertEqual(tuple(report.player for report in tick.reports), (0, 1))
        self.assertLess(duel.clients[0].movement.position[2], 0)
        self.assertGreater(duel.clients[1].movement.position[2], 2)
        self.assertEqual(duel.server[1].velocity[2], 0)

    def test_lethal_tie_uses_server_order_and_rejects_later_dead_attacker(self):
        duel = Duel(player(0, health=1), player(2, yaw=180, health=1))
        tick = duel.step(PUNCH, PUNCH)
        self.assertTrue(tick.attacks[0].damage.accepted)
        self.assertFalse(tick.attacks[1].admitted)
        self.assertEqual(duel.clients[1].health, 0)
        self.assertEqual(duel.server[0].damage.health, 1)
        self.assertEqual((tick.outcome.reason, tick.outcome.winner), (EndReason.DEATH, 0))
        with self.assertRaises(RuntimeError):
            duel.step()

    def test_repeated_attempts_respect_same_tick_and_tenth_decrement(self):
        duel = Duel(player(0), player(0.3, yaw=180))
        first = duel.step(DuelAction(attack_presses=3))
        self.assertEqual([e.damage.kind for e in first.attacks], [HitKind.FRESH, HitKind.REJECTED, HitKind.REJECTED])
        for resistant in range(19, 10, -1):
            tick = duel.step(PUNCH)
            self.assertIs(tick.attacks[0].damage.kind, HitKind.REJECTED)
            self.assertEqual(duel.server[1].damage.hurt_resistant_time, resistant)
        self.assertIs(duel.step(PUNCH).attacks[0].damage.kind, HitKind.FRESH)
        self.assertEqual(duel.server[1].damage.health, 18)

    def test_damage_override_updates_health_without_resetting_timers_or_sending_base_velocity(self):
        duel = Duel(player(0), player(1.5, yaw=180))
        duel.step(PUNCH)
        tick = duel.step(replace(PUNCH, weapon=Weapon.IRON_SWORD))
        event = tick.attacks[0]
        self.assertIs(event.damage.kind, HitKind.ADDITIONAL)
        self.assertEqual(event.damage.applied_damage, 6)
        self.assertIsNone(event.velocity)
        self.assertEqual(duel.server[1].damage.hurt_resistant_time, 19)
        self.assertEqual(duel.clients[1].hurt_time, 9)
        self.assertEqual(duel.clients[1].health, 13)

    def test_sprint_override_delivers_bonus_only_and_consumes_server_sprint(self):
        duel = Duel(player(0), player(2, yaw=180))
        run = DuelAction(movement=MovementInput(forward=True, sprint=True))
        duel.step(replace(run, attack_presses=1))
        self.assertTrue(duel.server[0].sprinting)
        self.assertIs(duel.step(replace(run, attack_presses=1)).attacks[0].damage.kind, HitKind.REJECTED)
        self.assertTrue(duel.server[0].sprinting)
        hit = duel.step(replace(run, attack_presses=1, weapon=Weapon.DIAMOND_SWORD)).attacks[0]
        self.assertIs(hit.damage.kind, HitKind.ADDITIONAL)
        self.assertTrue(hit.damage.sprint_bonus)
        self.assertEqual(hit.velocity.wire[2], 4000)
        self.assertFalse(duel.server[0].sprinting)
        self.assertTrue(duel.clients[0].movement.sprinting)
        self.assertFalse(duel.observe(1).opponent.sprinting)

    def test_sprint_hit_uses_server_yaw_and_delivers_before_client_travel(self):
        duel = Duel(player(0), player(2, yaw=180))
        duel.step(DuelAction(movement=MovementInput(forward=True, sprint=True)))
        previous = duel.clients[1].movement
        event = duel.step(replace(PUNCH, yaw=5)).attacks[0]
        self.assertTrue(event.damage.sprint_bonus)
        self.assertEqual(event.velocity.wire, (0, 3686, 7199))
        self.assertEqual(duel.server[0].yaw, 5)
        expected = step_movement(apply_velocity_packet(previous, event.velocity.wire),
                                 MovementInput(), FlatGround(4), yaw=180)
        self.assertEqual(duel.clients[1].movement, expected)
        self.assertNotEqual(duel.server[1].velocity, decode_velocity_packet(event.velocity.wire))

    def test_jump_requires_falling_for_critical_and_resets_on_landing(self):
        duel = Duel(player(0, weapon=Weapon.DIAMOND_SWORD), player(1.6, yaw=180))
        duel.step(DuelAction(movement=MovementInput(jump=True)))
        self.assertGreater(duel.server[0].feet[1], 4)
        self.assertEqual(duel.server[0].fall_distance, 0)
        for _ in range(6):
            duel.step()
        self.assertGreater(duel.server[0].fall_distance, 0)
        hit = duel.step(replace(PUNCH, pitch=30)).attacks[0].damage
        self.assertTrue(hit.critical_eligible)
        self.assertEqual(hit.applied_damage, 12)
        for _ in range(5):
            duel.step()
        self.assertTrue(duel.server[0].on_ground)
        self.assertEqual(duel.server[0].fall_distance, 0)

    def test_block_and_armor_reduce_damage_and_blocking_gates_next_press(self):
        duel = Duel(player(0, weapon=Weapon.DIAMOND_SWORD),
                    player(1.8, yaw=180, weapon=Weapon.WOOD_SWORD, armor=20))
        blocked = duel.step(PUNCH, DuelAction(block=True, movement=MovementInput(forward=True, sprint=True)))
        self.assertAlmostEqual(blocked.attacks[0].damage.applied_damage, 0.9)
        self.assertFalse(duel.clients[1].movement.sprinting)
        self.assertEqual(duel.step(second=PUNCH).attacks, ())  # release after item-use input gate
        self.assertFalse(duel.observe(0).opponent.blocking)

    def test_blocking_slows_movement_and_does_not_prevent_jumping(self):
        start = player(0, weapon=Weapon.WOOD_SWORD)
        controls = MovementInput(forward=True, sprint=True, jump=True)
        blocked = Duel(start, player(3))
        unblocked = Duel(start, player(3))
        blocked.step(DuelAction(movement=controls, block=True))
        unblocked.step(DuelAction(movement=controls))
        a, b = blocked.clients[0].movement, unblocked.clients[0].movement
        self.assertFalse(a.sprinting)
        self.assertTrue(b.sprinting)
        self.assertEqual(a.position[1], b.position[1])
        self.assertGreater(a.position[2], 0)
        self.assertLess(a.position[2], b.position[2])

    def test_collision_adds_server_residual_for_later_knockback_without_local_push(self):
        duel = Duel(player(0), player(0.6, yaw=180))
        duel.step()
        self.assertEqual(duel.clients[1].movement.velocity[2], 0)
        self.assertGreater(duel.server[1].velocity[2], 0)
        event = duel.step(PUNCH).attacks[0]
        self.assertGreater(event.velocity.wire[2], 3200)
        self.assertEqual(event.velocity.wire[1], 2886)

    def test_seeded_overlap_replays_and_timeout_reports_draw(self):
        def run(seed):
            duel = Duel(player(0), player(0, yaw=180), seed=seed, config=DuelConfig(max_ticks=2))
            first = duel.step(PUNCH)
            result = duel.step()
            return first, result, duel.clients, duel.server

        first, timeout, *_ = run(9)
        self.assertEqual(run(9), run(9))
        self.assertNotEqual(first.attacks[0].velocity.wire, run(10)[0].attacks[0].velocity.wire)
        self.assertEqual((timeout.outcome.reason, timeout.outcome.winner), (EndReason.TIMEOUT, None))

    def test_miss_then_release_and_invalid_action(self):
        duel = Duel(player(0, yaw=90), player(2, yaw=180))
        before = duel.clients
        with self.assertRaises(ValueError):
            duel.step(PUNCH, DuelAction(attack_presses=-1))
        self.assertEqual(duel.clients, before)
        self.assertEqual(duel.step(replace(PUNCH, attack_held=True)).attacks, ())
        self.assertEqual(duel.clients[0].miss_counter, 10)
        self.assertEqual(duel.step(replace(PUNCH, yaw=0)).attacks, ())
        self.assertEqual(duel.clients[0].miss_counter, 0)
        self.assertTrue(duel.step(PUNCH).attacks[0].damage.accepted)


if __name__ == "__main__":
    unittest.main()
