import unittest
from dataclasses import replace

from physics.benchmark import run_match
from physics.damage import PlayerDamageState, Weapon
from physics.duel import AttackIntent, Duel, DuelAction, DuelConfig, TargetingYaw
from physics.movement import FlatGround, MovementInput, step_movement
from physics.scheduler import ArmSwing, DuelScheduler, SelectWeapon, SprintAction, Stage, SwordUse
from physics.timing import TickClock
from physics.tracking import PlayerTracker, RemoteHead, RemotePlayer, RemotePose
from test_duel_physics import PUNCH, player


def idle(p, tick):
    return DuelAction()


class FidelityTests(unittest.TestCase):
    def test_body_yaw_matches_a_recorded_flick_without_advancing_head_or_server_yaw(self):
        # Same aim transition as Lunar trial 1, click 4.
        for mode in TargetingYaw:
            with self.subTest(mode=mode):
                duel = Duel(player(0, yaw=18.095316), player(2),
                            config=DuelConfig(targeting_yaw=mode))
                scheduler = DuelScheduler(duel, delay_ns=lambda packet, now: 1 if packet.to_server else 0)
                flick = replace(PUNCH, yaw=7.8297076, pitch=.34798375)
                result = scheduler.step(lambda p, t: flick if not p else idle(p, t))
                packets = [type(row.packet.payload) for row in result.packets
                           if row.stage is Stage.GENERATED and row.packet.player == 0]
                self.assertIs(packets[0], ArmSwing)
                self.assertEqual(AttackIntent in packets, mode is TargetingYaw.BODY)
                self.assertEqual(duel.server[0].yaw, 18.095316)
                self.assertFalse(result.server.attacks)
                following = scheduler.step(idle)
                self.assertEqual([event.damage.accepted for event in following.server.attacks],
                                 [True] if mode is TargetingYaw.BODY else [])

    def test_boundary_bursts_preserve_pick_dispatch_admission_and_damage(self):
        # Exact tracker-grid coordinates also used by the mapped fixture and manual runbook.
        for x, z, hit in ((0, 3.375, True), (0, 3.40625, False),
                          (.375, 2, True), (.40625, 2, False),
                          (-.375, 2, True), (-.40625, 2, False)):
            for mode in TargetingYaw:
                with self.subTest(x=x, z=z, mode=mode):
                    target = player(z)
                    target = replace(target, movement=replace(target.movement, position=(x, 4, z)))
                    duel = Duel(player(0), target, config=DuelConfig(targeting_yaw=mode))
                    scheduler = DuelScheduler(duel)
                    burst = replace(PUNCH, attack_presses=2)
                    result = scheduler.step(lambda p, t: burst if not p else idle(p, t))
                    wire = [type(row.packet.payload) for row in result.packets
                            if row.stage is Stage.GENERATED and row.packet.player == 0
                            and isinstance(row.packet.payload, (ArmSwing, AttackIntent))]
                    self.assertEqual(wire, [ArmSwing, AttackIntent] * 2 if hit else [ArmSwing])
                    self.assertEqual([event.admitted for event in result.server.attacks], [True, True] if hit else [])
                    self.assertEqual([event.damage.accepted for event in result.server.attacks],
                                     [True, False] if hit else [])

    def test_next_tick_picks_again_after_released_miss(self):
        duel = Duel(player(0, yaw=90), player(2), config=DuelConfig(targeting_yaw=TargetingYaw.BODY))
        scheduler = DuelScheduler(duel)
        miss = scheduler.step(lambda p, t: PUNCH if not p else idle(p, t))
        self.assertFalse(miss.server.attacks)
        self.assertEqual(duel.clients[0].miss_counter, 0)
        hit = scheduler.step(lambda p, t: replace(PUNCH, yaw=0) if not p else idle(p, t))
        self.assertTrue(hit.server.attacks[0].damage.accepted)
        repeated = scheduler.step(lambda p, t: PUNCH if not p else idle(p, t))
        self.assertTrue(repeated.server.attacks[0].admitted)
        self.assertFalse(repeated.server.attacks[0].damage.accepted)

    def test_local_prediction_is_independent_of_server_rejection_and_reports(self):
        start = player(0)
        start = replace(start, movement=replace(start.movement, velocity=(.2, .03, .4), sprint_ticks=30))
        target = replace(player(2, yaw=180),
                         damage=PlayerDamageState(hurt_resistant_time=19, last_damage=1))
        duel = Duel(start, target)
        scheduler = DuelScheduler(duel, delay_ns=lambda packet, now: 1 if packet.to_server else 0)
        action = replace(PUNCH, attack_presses=2, movement=MovementInput(forward=True, sprint=True),
                         weapon=Weapon.IRON_SWORD)
        first = scheduler.step(lambda p, t: action if p == 0 else idle(p, t))
        sent = [type(e.packet.payload) for e in first.packets if e.stage is Stage.GENERATED and e.packet.player == 0]
        self.assertEqual(sent[:5], [ArmSwing, SelectWeapon, AttackIntent, ArmSwing, AttackIntent])
        self.assertNotIn(SprintAction, sent)  # It restarted before comparing the last reported bit.
        self.assertEqual(first.server.attacks, ())
        self.assertEqual(duel.server[0].velocity, (.2, .03, .4))
        decelerated = replace(start.movement, velocity=(.12, .03, .24), sprint_ticks=0, air_sprinting=True)
        expected = step_movement(decelerated, action.movement, FlatGround(4), yaw=0)
        self.assertEqual(duel.clients[0].movement, expected)
        second = scheduler.step(idle)
        self.assertEqual([h.damage.accepted for h in second.server.attacks], [False, False])
        self.assertTrue(duel.server[0].sprinting)
        self.assertEqual(duel.server[1].damage.health, 20)

    def test_airborne_sprint_reset_preserves_previous_air_factor(self):
        first = player(0)
        first = replace(first, movement=replace(first.movement, position=(0, 5, 0),
                                               velocity=(.2, 0, .4), on_ground=False, sprint_ticks=600))
        second = player(2, yaw=180)
        second = replace(second, movement=replace(second.movement, position=(0, 5, 2), on_ground=False))
        duel = Duel(first, second)
        scheduler = DuelScheduler(duel)
        action = replace(PUNCH, movement=MovementInput(forward=True))
        result = scheduler.step(lambda p, t: action if not p else idle(p, t))
        self.assertTrue(result.server.attacks[0].damage.accepted)
        state = replace(first.movement, velocity=(.12, 0, .24), sprint_ticks=0, air_sprinting=True)
        self.assertEqual(duel.clients[0].movement, step_movement(state, action.movement, FlatGround(4), yaw=0))
        self.assertFalse(duel.clients[0].movement.sprinting)

    def test_pick_reads_old_head_yaw_new_pitch_and_miss_swings(self):
        duel = Duel(player(0, yaw=90), player(2, yaw=180))
        scheduler = DuelScheduler(duel)
        turn_click = replace(PUNCH, yaw=0)
        first = scheduler.step(lambda p, t: turn_click if p == 0 else idle(p, t))
        self.assertEqual(first.server.attacks, ())
        self.assertEqual(sum(e.stage is Stage.GENERATED and isinstance(e.packet.payload, ArmSwing)
                             for e in first.packets), 1)
        self.assertEqual(duel.clients[0].head_yaw, 0)
        second = scheduler.step(lambda p, t: PUNCH if not p else idle(p, t))
        self.assertTrue(second.server.attacks[0].damage.accepted)

        duel = Duel(player(0), player(2, yaw=180))
        pitch = DuelScheduler(duel).step(lambda p, t: replace(PUNCH, pitch=80) if not p else idle(p, t))
        self.assertFalse(pitch.server.attacks)

    def test_hotbar_polling_while_using_item_drains_click_and_clears_on_living_update(self):
        duel = Duel(player(0, weapon=Weapon.IRON_SWORD), player(2))
        scheduler = DuelScheduler(duel)
        scheduler.step(lambda p, t: DuelAction(block=not p))
        changed = scheduler.step(lambda p, t: replace(PUNCH, block=True, weapon=Weapon.DIAMOND_SWORD)
                                 if not p else idle(p, t))
        self.assertFalse(changed.server.attacks)
        self.assertFalse(any(isinstance(e.packet.payload, (SwordUse, SelectWeapon)) for e in changed.packets))
        self.assertFalse(duel.clients[0].blocking)
        self.assertTrue(duel.server[0].damage.blocking)
        following = scheduler.step(idle)
        self.assertTrue(any(isinstance(e.packet.payload, SelectWeapon) for e in following.packets))
        self.assertFalse(duel.server[0].damage.blocking)

    def test_tracker_uses_quantized_deltas_signed_angles_and_ground_teleports(self):
        state = Duel(player(0), player(2)).server[0]
        tracker = PlayerTracker(state)
        self.assertEqual(tracker.tick(replace(state, feet=(-.07, 4, 0))), ())
        self.assertEqual(tracker.tick(replace(state, feet=(-.126, 4, 0))), ())
        self.assertEqual(tracker.tick(replace(state, feet=(-.126, 4, 0), yaw=90)),
                         (RemotePose((-5, 0, 0), (64, 0), True),))
        self.assertEqual(tracker.tick(replace(state, feet=(-.126, 4.42, 0), yaw=90,
                                              on_ground=False, airborne_dirty=True)),
                         (RemotePose((-5, 141, 0), (64, 0), False, absolute=True),))
        head = tracker.tick(replace(state, on_ground=False, feet=(-.126, 4.42, 0),
                                    yaw=90, head_yaw=-179))
        self.assertIn(RemoteHead(-128), head)

    def test_relative_byte_boundary_and_stationary_position_refresh(self):
        state = Duel(player(0), player(2)).server[0]
        left = PlayerTracker(state)
        right = PlayerTracker(state)
        self.assertEqual(left.tick(replace(state, feet=(-4, 4, 0))),
                         (RemotePose((-128, 0, 0), None, True),))
        self.assertEqual(right.tick(replace(state, feet=(4, 4, 0))),
                         (RemotePose((128, 128, 0), (0, 0), True, absolute=True),))
        still = PlayerTracker(state)
        self.assertTrue(all(still.tick(state) == () for _ in range(58)))
        self.assertEqual(still.tick(state), (RemotePose((0, 0, 0), None, True),))

    def test_interpolation_updates_across_three_local_ticks_and_wraps_yaw(self):
        state = Duel(player(0, yaw=168.75), player(2)).server[0]
        remote = RemotePlayer(state)
        remote.apply_pose(RemotePose((96, 32, -96), (-120, 32), False))
        self.assertEqual(remote.view.feet, (0, 4, 0))
        self.assertFalse(remote.view.on_ground)
        for i, yaw in enumerate((176.25, 183.75, 191.25), 1):
            remote.tick()
            self.assertEqual(remote.view.yaw, yaw)
            self.assertEqual(remote.view.pitch, i * 15)
            self.assertAlmostEqual(remote.view.feet[1], 4 + i / 3)
            self.assertEqual((remote.view.feet[0], remote.view.feet[2]), (i, -i))

    def test_position_only_packet_restarts_interpolation_at_current_angles(self):
        remote = RemotePlayer(Duel(player(0), player(2)).server[0])
        remote.apply_pose(RemotePose((0, 0, 0), (64, 32), True))
        remote.tick()
        remote.apply_pose(RemotePose((12, 0, 0), None, True))
        for _ in range(3):
            remote.tick()
        self.assertEqual((remote.view.feet[0], remote.view.yaw, remote.view.pitch), (.375, 30, 15))

    def test_landing_absolute_does_not_update_sender_base_below_threshold(self):
        state = Duel(player(0), player(2)).server[0]
        in_air = replace(state, feet=(0, 4.09375, 0), on_ground=False)
        tracker = PlayerTracker(in_air)
        remote = RemotePlayer(in_air)
        (landing,) = tracker.tick(state)
        self.assertEqual(landing, RemotePose((0, 128, 0), (0, 0), True, absolute=True))
        remote.apply_pose(landing)
        for _ in range(3):
            remote.tick()
        self.assertEqual(remote.view.feet[1], 4)
        for _ in range(57):
            self.assertEqual(tracker.tick(state), ())
        (refresh,) = tracker.tick(state)
        self.assertEqual(refresh, RemotePose((0, -3, 0), None, True))
        remote.apply_pose(refresh)
        for _ in range(3):
            remote.tick()
        self.assertEqual(remote.view.feet[1], 3.90625)

    def test_tie_order_is_explicit_and_mirrored_phases_swap_results(self):
        def race(order):
            duel = Duel(player(0, health=1), player(2, yaw=180, health=1))
            scheduler = DuelScheduler(duel, client_clocks=(TickClock(), TickClock()), client_order=order)
            return scheduler.step(lambda p, t: PUNCH).server.outcome.winner
        self.assertEqual((race((0, 1)), race((1, 0))), (0, 1))
        for mode in ("causal", "latency"):
            a = run_match(6, 19, 360, mode, mirrored_phases=True)
            b = run_match(7, 19, 360, mode, mirrored_phases=True)
            self.assertEqual(a.winner, None if b.winner is None else 1 - b.winner)
            self.assertEqual(a.health, b.health[::-1])
            self.assertEqual(a.ticks, b.ticks)
