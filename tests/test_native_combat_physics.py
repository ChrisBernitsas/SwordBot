from dataclasses import replace
from math import atan2, degrees
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
import shutil
import unittest

from physics.client_feedback import RemoteSwing
from physics.combat_rules import EXPERIMENTAL_HYPIXEL, REPORTED_HYPOTHESIS, VANILLA
from physics.damage import HitKind, PlayerDamageState, Weapon
from physics.duel import AttackIntent, Duel, DuelAction, DuelConfig, PlayerSetup, TargetingYaw, VelocityUpdate
from physics.equipment import BEDWARS_ARMOR
from physics.event_wave_benchmark import DeadlineClock, state_values
from physics.item_use import RightClick
from physics.movement import ClientMovement, FlatGround, MovementInput, step_movement
from physics.native_combat_replay import Probes
from physics.native_event_wave import Command, Deadline, EventWave, Fixture, PacketKind, WaveInputs, WaveStage, build
from physics.scheduler import (ArmSwing, DuelScheduler, HealthUpdate, HurtUpdate, RemoteHurt,
                               SelectedStackReplacement, SelectWeapon, Stage, SwordUse)
from physics.tracking import RemoteFlags
from test_native_tracking_physics import received, sent

MS = 1_000_000
WEAPONS = tuple(Weapon)
KINDS = tuple(HitKind)
STAGES = {value: WaveStage[value.name] for value in Stage}


def packet_reference(packet):
    if isinstance(packet, RemoteFlags):
        return PacketKind.TRACK_FLAGS, packet.sprinting, packet.sneaking, packet.blocking, WEAPONS.index(packet.weapon)
    if isinstance(packet, VelocityUpdate):
        return PacketKind.VELOCITY, packet.wire
    if isinstance(packet, SelectWeapon):
        return PacketKind.SELECT, WEAPONS.index(packet.weapon)
    if isinstance(packet, SelectedStackReplacement):
        return PacketKind.REPLACE_STACK, WEAPONS.index(packet.slot) if packet.slot is not None else 0, packet.damage
    if isinstance(packet, SwordUse):
        return PacketKind.SWORD_USE, packet.active
    if isinstance(packet, (AttackIntent, ArmSwing, RemoteSwing)):
        return {AttackIntent: PacketKind.ATTACK, ArmSwing: PacketKind.SWING, RemoteSwing: PacketKind.REMOTE_SWING}[type(packet)],
    if isinstance(packet, (HurtUpdate, RemoteHurt)):
        return (PacketKind.OWN_HURT if isinstance(packet, HurtUpdate) else PacketKind.REMOTE_HURT), packet.ticks
    if isinstance(packet, HealthUpdate):
        return PacketKind.HEALTH, packet.health
    return sent(packet)


def packet_native(p):
    if p.kind == PacketKind.TRACK_FLAGS:
        return p.kind, bool(p.flag & 1), bool(p.flag & 2), bool(p.flag & 4), p.flag >> 3
    if p.kind in (PacketKind.SELECT, PacketKind.SWORD_USE, PacketKind.OWN_HURT, PacketKind.REMOTE_HURT):
        return p.kind, p.flag
    if p.kind in (PacketKind.ATTACK, PacketKind.SWING, PacketKind.REMOTE_SWING):
        return p.kind,
    if p.kind == PacketKind.VELOCITY:
        return p.kind, tuple(map(int, p.feet))
    if p.kind == PacketKind.REPLACE_STACK:
        return p.kind, p.flag, int(p.feet[0]) if p.flag else 0
    if p.kind == PacketKind.HEALTH:
        return p.kind, p.feet[0]
    return received(p)


def scheduler_for(fixture, players, seed):
    from physics.terrain import Terrain
    terrain = fixture.world if isinstance(fixture.world, Terrain) else None
    duel = Duel(*players, seed=seed, config=DuelConfig(
        max_ticks=None if fixture.end is Deadline.OPEN else len(fixture.deadlines),
        administrative_limit=fixture.end is Deadline.TRUNCATE, targeting_yaw=fixture.targeting,
        floor_height=fixture.world.height, slipperiness=fixture.world.slipperiness, terrain=terrain, combat_rules=fixture.combat_rules))
    first = fixture.first_player
    streams = [[iter(values) if values else None for values in lanes]
               for lanes in (fixture.outbound_delays, fixture.inbound_delays, fixture.swing_delays)]

    def delay(packet, _):
        player = packet.player
        stream = streams[2][player] if isinstance(packet.payload, RemoteSwing) else None
        direction = 0 if packet.to_server else 1
        if stream is None:
            stream = streams[direction][player]
        return next(stream) if stream is not None else (fixture.outbound if packet.to_server else fixture.inbound)[player]

    scheduler = DuelScheduler(duel, server_clock=DeadlineClock(fixture.deadlines), delay_ns=delay,
                              client_order=(first, 1-first), client_feedback=True)
    scheduler._client_frames = [iter([(time, len(commands)) for time, commands in lane] + [(1 << 61, 0)])
                                for lane in fixture.frames]
    scheduler._next_frame = [next(lane) for lane in scheduler._client_frames]
    return scheduler


def scenarios():
    for seed in range(96):
        rng = Random(seed)
        overlap = seed % 8 == 0
        dist = 0.003 if overlap else rng.uniform(1.6, 3.4)
        offset = rng.uniform(-.2, .2) if not overlap else 0.
        heading = degrees(atan2(-offset, dist))
        players = tuple(PlayerSetup(
            ClientMovement((offset * p, 4.2 if seed % 6 == 2 and p == 0 else 4., dist*p),
                           (0., -.08, rng.uniform(-.09, .09)), not (seed % 6 == 2 and p == 0),
                           sprint_ticks=600 if seed % 4 == 1 else 0),
            PlayerDamageState(rng.choice((5., 10., 20.)), blocking=(seed % 5 == 1 and p == 1)),
            Weapon.IRON_SWORD if p else Weapon.EMPTY_HAND, heading + 180. * p,
            fall_distance=.2 if seed % 6 == 2 and p == 0 else 0.,
            armor=rng.choice(BEDWARS_ARMOR) if seed % 4 else None) for p in (0, 1))
        deadlines = tuple(i * 50 * MS for i in range(1, 49))
        frames = []
        for p in (0, 1):
            lane = []
            for t in range(50):
                time = (t * 47 + p * 11) * MS
                commands = []
                for _ in range(2 if t % 9 == 2 else 0 if t % 9 == 7 else 1):
                    movement = MovementInput(forward=rng.random() < .6, back=rng.random() < .08,
                                             left=rng.random() < .16, right=rng.random() < .16,
                                             jump=(t > 0 and rng.random() < .12), sprint=rng.random() < .62,
                                             sneak=rng.random() < .15)
                    starts = t <= 1
                    yaw = heading + p * 180. + (rng.choice((0, 0, 12, -15, 82)) if not starts else 0.)
                    queued = (3 if p == 0 else 1) if starts else rng.randrange(4)
                    use = RightClick(int(rng.random() < .3), rng.random() < .5) if not starts and t % 4 else None
                    cmd = DuelAction(movement, yaw, 0., queued, rng.random() < .15,
                                     use is None and (p == 1 and seed % 5 == 1 if starts else rng.random() < .3),
                                     (Weapon.IRON_SWORD if p == 0 and t == 1 else
                                      rng.choice(WEAPONS) if t > 3 and t % 7 == 0 else None),
                                     right_click=use)
                    commands.append(cmd)
                lane.append((time, tuple(commands)))
            frames.append(tuple(lane))
        delays = tuple(tuple(rng.randrange(0, 110) * MS for _ in range(900)) for _ in (0, 1))
        yield seed, players, tuple(frames), deadlines, (delays if seed % 3 else ((), ()))


def reference(fixture, players, seed, frames):
    scheduler = scheduler_for(fixture, players, seed)
    iterators = [iter(action for _, actions in lane for action in actions) for lane in frames]
    events, hits = [], []
    while scheduler.duel.outcome is None:
        result = scheduler.step(lambda p, _: next(iterators[p]))
        events.extend((e.time_ns, STAGES[e.stage], e.sequence, e.packet.player, packet_reference(e.packet.payload))
                      for e in result.packets)
        hits.extend((result.time_ns, a.intent.attacker, a.admitted, KINDS.index(a.damage.kind),
                     a.damage.critical_eligible, a.damage.sprint_bonus, a.damage.incoming_damage,
                     a.damage.applied_damage, a.damage.target.health) for a in result.server.attacks)
    return scheduler, events, hits


@unittest.skipUnless(shutil.which("c++"), "native shard requires a C++ compiler")
class CombatParityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = TemporaryDirectory()
        cls.addClassCleanup(root.cleanup)
        cls.library = build(Path(root.name) / "wave.so")

    def test_slower_stances_cancel_sprint_without_erasing_carry(self):
        probes = Probes(self.library)
        floor = FlatGround(4.)
        initial = ClientMovement((0., 4., 0.), (0., -.0784, .24), True, sprint_ticks=100)
        cases = ((False, False, .1274, True), (True, False, .0294, False),
                 (False, True, .0196, False), (True, True, .00588, False))
        for sneak, block, acceleration, sprinting in cases:
            with self.subTest(sneak=sneak, block=block):
                # The released sprint binding does not cancel ordinary forward sprint.
                keys = MovementInput(forward=True, sneak=sneak)
                modeled = step_movement(initial, keys, floor, yaw=0., using_item=block)
                native = probes.travel(initial, keys, floor, yaw=0., using_item=block)
                self.assertEqual(native.position, modeled.position)
                self.assertEqual(native.velocity, modeled.velocity)
                self.assertEqual(native.sprinting, sprinting)
                self.assertEqual(modeled.sprinting, sprinting)
                self.assertAlmostEqual(modeled.position[2], .24 + acceleration)
                self.assertAlmostEqual(modeled.velocity[2], (.24 + acceleration) * .546)

    def test_randomized_duels(self):
        counts = {k: 0 for k in range(3)}
        for seed, players, frames, deadlines, delays in scenarios():
            with self.subTest(seed=seed):
                rules = (VANILLA, REPORTED_HYPOTHESIS, EXPERIMENTAL_HYPIXEL)[seed % 3]
                if seed % 5 == 1:
                    rules = replace(REPORTED_HYPOTHESIS, horizontal=.31, vertical=.28, vertical_limit=.37,
                                    vertical_divisor=3.1, sprint_horizontal=.42)
                fixture = Fixture.fight(players, tuple(tuple((time, tuple(map(Command.combat, actions)))
                                                             for time, actions in lane) for lane in frames),
                                        deadlines, seed=seed, first_player=seed % 2,
                                        targeting=(TargetingYaw.HEAD if seed % 3 else TargetingYaw.BODY),
                                        outbound_delays=delays, inbound_delays=delays, swing_delays=delays,
                                        combat_rules=rules)
                ref, events, hits = reference(fixture, players, seed, frames)
                with EventWave(self.library, WaveInputs((fixture,))) as wave:
                    wave.advance(len(deadlines), trace=True)
                    trace = wave.trace()
                    outcome, damage = wave.combat_states()
                    actual_state = state_values(wave.states()[0])
                native = [(r.time, WaveStage(r.stage), r.sequence, r.packet.player, packet_native(r.packet))
                          for r in trace if r.stage <= WaveStage.APPLIED]
                # State is double precision, including wire velocity decoded at application.
                for a, b in zip(native, events, strict=True):
                    self.assertEqual(a[:4], b[:4])
                    if a[4][0] == PacketKind.MOVEMENT and a[4][2] is not None:
                        self.assertEqual(a[4][:2] + a[4][3:], b[4][:2] + b[4][3:])
                        for x, y in zip(a[4][2], b[4][2], strict=True):
                            self.assertAlmostEqual(x, y, places=11)
                    else:
                        self.assertEqual(a, b)
                native_hits = [(r.time, r.packet.player, bool(r.packet.grounded), r.packet.flag,
                                bool(r.packet.has_position), bool(r.packet.has_look), *r.packet.feet)
                               for r in trace if r.stage == WaveStage.HIT_RESULT]
                self.assertEqual(native_hits, hits)
                for h in hits:
                    counts[h[3]] += 1
                duel = ref.duel
                self.assertEqual(outcome[0], -1 if duel.outcome.winner is None else duel.outcome.winner)
                for p, b in enumerate(duel.server):
                    d = b.damage
                    self.assertEqual(damage[p].values(), (d.health, d.max_health, d.last_damage,
                        d.hurt_resistant_time, d.max_hurt_resistant_time, d.hurt_time, d.armor_points, d.blocking, d.protection_epf))
                # State movement is checked through all generated C03s above; compare the endpoint too.
                actual = actual_state[1]
                for p, target in enumerate(duel.server):
                    self.assertEqual(actual[p][2:], (target.yaw, target.pitch, target.fall_distance,
                                                     target.on_ground, target.sprinting, target.sneaking))
                    for a, b in zip((*actual[p][0], *actual[p][1]), (*target.feet, *target.velocity), strict=True):
                        self.assertAlmostEqual(a, b, places=11)
        self.assertTrue(all(counts.values()), counts)

    def test_stale_targeting_and_critical_sprint_override(self):
        yaw_zero = Command.combat(DuelAction(yaw=0., pitch=0., attack_presses=3))
        far_mover = Command.combat(DuelAction(yaw=0., pitch=0.))
        first = PlayerSetup(ClientMovement((0., 4., 0.), (0., -.08, 0.), True))
        second = PlayerSetup(ClientMovement((0., 4., 2.5), (0., -.08, 4.), True))
        stale = Fixture.fight((first, second), (((50*MS, (yaw_zero,)),), ((0, (far_mover,)),)),
                              (0, 50*MS), inbound=(800*MS, 0))
        attacker = PlayerSetup(ClientMovement((0., 4.35, 0.), (0., -.08, .1), False, sprint_ticks=600),
                               weapon=Weapon.IRON_SWORD, fall_distance=.2)
        defender = PlayerSetup(ClientMovement((0., 4., 2.5), (0., -.08, 0.), True),
                               PlayerDamageState(20., hurt_resistant_time=16, last_damage=1, blocking=True),
                               Weapon.DIAMOND_SWORD, armor=BEDWARS_ARMOR[-1])
        crit_click = Command.combat(DuelAction(yaw=0., pitch=10., attack_presses=3))
        override = Fixture.fight((attacker, defender), (((0, (crit_click,)),), ()), (0,))
        with EventWave(self.library, WaveInputs((stale, override))) as wave:
            wave.advance(2, trace=True)
            trace = wave.trace()
            final = wave.states()
        results = [[r for r in trace if r.arena == i and r.stage == WaveStage.HIT_RESULT] for i in range(2)]
        self.assertEqual([(r.packet.grounded, r.packet.flag) for r in results[0]], [(0, 0)] * 3)
        self.assertEqual([(r.packet.grounded, r.packet.flag) for r in results[1]], [(1, 1), (1, 0), (1, 0)])
        self.assertEqual(results[1][0].packet.feet[0], 10.5)
        self.assertTrue(results[1][0].packet.has_position and results[1][0].packet.has_look)
        self.assertEqual(tuple(final[1].server[1].velocity), (0., .020000000000000004, .5))
        self.assertFalse(any(r.packet.kind == PacketKind.VELOCITY for r in trace))

    def test_own_sprint_metadata_can_preempt_the_next_local_attack_slowdown(self):
        from physics.scheduler import OwnSprintFlag, OwnSprintSpeed

        players = (
            PlayerSetup(ClientMovement((0., 4., 0.), (0., -.0784, .2), True, sprint_ticks=50)),
            PlayerSetup(ClientMovement((0., 4., 2.), (0., -.0784, 0.), True), yaw=180.),
        )
        action = DuelAction(MovementInput(forward=True, sprint=True), yaw=0., pitch=0., attack_presses=1)
        commands = ((0, (Command.combat(action),)), (50*MS, (Command.combat(action),)))
        for delay in (0, 70*MS):
            with self.subTest(inbound_ns=delay):
                fixture = Fixture.fight(players, (commands, ()), (0, 50*MS), inbound=(delay, 0))
                reference = scheduler_for(fixture, players, 0)
                first = reference.step(lambda *_: action)
                self.assertTrue(first.server.attacks[0].damage.sprint_bonus)
                self.assertTrue(reference.duel.clients[0].movement.sprinting)
                before = []

                def next_action(player, _):
                    before.append(reference.observe(player).own.movement)
                    return action

                second = reference.step(next_action)
                self.assertEqual(len(second.server.attacks), 1)
                self.assertFalse(second.server.attacks[0].damage.accepted)
                self.assertEqual(before[0].sprinting, bool(delay))
                self.assertEqual(before[0].sprint_ticks, 600)
                motion = before[0]
                if delay:
                    x, y, z = motion.velocity
                    motion = replace(motion, velocity=(.6*x, y, .6*z), sprint_ticks=0, air_sprinting=True)
                expected = step_movement(motion, action.movement, FlatGround(4), yaw=0.)
                self.assertEqual(reference.duel.clients[0].movement, expected)
                applied = [type(e.packet.payload) for e in second.packets if e.stage is Stage.APPLIED and
                           isinstance(e.packet.payload, (OwnSprintFlag, OwnSprintSpeed))]
                self.assertEqual(applied, [] if delay else [OwnSprintFlag, OwnSprintSpeed])
                with EventWave(self.library, WaveInputs((fixture,))) as wave:
                    wave.advance(2, trace=True)
                    traces = wave.trace()
                    self.assertEqual(wave.states()[0].local[0].movement(), reference.duel.clients[0].movement)
                native_applied = [e.packet.kind for e in traces if e.stage == WaveStage.APPLIED
                                  and e.packet.kind in (PacketKind.OWN_SPRINT_FLAG, PacketKind.OWN_SPRINT_SPEED)]
                self.assertEqual(native_applied, [] if delay else [PacketKind.OWN_SPRINT_FLAG, PacketKind.OWN_SPRINT_SPEED])

    def test_accepted_sword_hit_corrects_equal_damage_stack_in_both_backends(self):
        players = (
            PlayerSetup(ClientMovement((0., 4., 0.), (0., -.0784, 0.), True),
                        PlayerDamageState(armor_points=13), Weapon.WOOD_SWORD),
            PlayerSetup(ClientMovement((0., 4., 2.), (0., -.0784, 0.), True),
                        weapon=Weapon.WOOD_SWORD, yaw=180.))
        strike = DuelAction(yaw=180., pitch=0., attack_presses=1)
        for held, presses, sync, unbreakable in (
            (True, 1, False, False), (True, 2, False, False), (False, 1, False, False),
            (True, 1, True, False), (False, 1, True, False),
            (True, 1, False, True), (False, 1, True, True),
        ):
            with self.subTest(held=held, presses=presses, sync=sync, unbreakable=unbreakable):
                opening = DuelAction(yaw=0., pitch=0., attack_presses=presses, right_click=RightClick(1, True))
                follow = DuelAction(yaw=0., pitch=0., right_click=RightClick(held=held))
                release = DuelAction(yaw=0., pitch=0., right_click=RightClick())
                idle = DuelAction(yaw=180., pitch=0.)
                frames = (((10*MS, (opening,)), (60*MS, (follow,)), (110*MS, (release,))),
                          ((20*MS, (idle,)), (120*MS, (strike,))))
                fixture = Fixture.fight(players,
                    tuple(tuple((time, tuple(map(Command.combat, actions))) for time, actions in lane) for lane in frames),
                    (50*MS, 100*MS, 150*MS), combat_rules=replace(
                        VANILLA, synchronize_blocking=sync, unbreakable_equipment=unbreakable))
                scheduler = scheduler_for(fixture, players, 0)
                actions = ((opening, follow, release), (idle, strike))
                streams = tuple(iter(lane) for lane in actions)
                action = lambda p, _: next(streams[p])
                first = scheduler.step(action)
                self.assertEqual(scheduler._local_wear[0].get(Weapon.WOOD_SWORD, 0), 0 if unbreakable else presses)
                self.assertEqual([hit.damage.accepted for hit in first.server.attacks], [True] + [False] * (presses - 1))
                ticks = [first, scheduler.step(action), scheduler.step(action)]
                self.assertEqual(scheduler._server_wear[0].get(Weapon.WOOD_SWORD, 0), int(not unbreakable))
                self.assertEqual(scheduler._local_wear[0].get(Weapon.WOOD_SWORD, 0), int(not unbreakable))
                self.assertFalse(scheduler.duel.clients[0].blocking)
                stale = held and not sync and not unbreakable
                self.assertEqual(scheduler.duel.server[0].damage.blocking, stale)
                self.assertAlmostEqual(ticks[2].server.attacks[0].damage.applied_damage,
                                       1.44 if stale else 2.40, places=5)
                self.assertEqual([e.packet.payload for e in ticks[1].packets if e.stage is Stage.APPLIED and
                                  isinstance(e.packet.payload, SelectedStackReplacement)],
                                 [] if unbreakable else [SelectedStackReplacement(Weapon.WOOD_SWORD, 1)])
                self.assertEqual([e.packet.payload for e in ticks[1].packets if e.stage is Stage.GENERATED and
                                  isinstance(e.packet.payload, SwordUse)], [SwordUse(False)] if not held or sync and not unbreakable else [])
                with EventWave(self.library, WaveInputs((fixture,))) as wave:
                    wave.advance(3, trace=True)
                    trace = wave.trace()
                py_events = [(e.time_ns, STAGES[e.stage], e.sequence, e.packet.player, packet_reference(e.packet.payload))
                             for tick in ticks for e in tick.packets]
                native = [(e.time, e.stage, e.sequence, e.packet.player, packet_native(e.packet))
                          for e in trace if e.stage <= WaveStage.APPLIED]
                self.assertEqual(native, py_events)

    def test_exhausted_sword_sends_empty_slot_correction(self):
        players = (
            PlayerSetup(ClientMovement((0., 4., 0.), (0., -.0784, 0.), True), weapon=Weapon.GOLD_SWORD),
            PlayerSetup(ClientMovement((0., 4., 2.), (0., -.0784, 0.), True),
                        PlayerDamageState(1000., 1000.)))
        swing = DuelAction(yaw=0., pitch=0., attack_presses=1)
        frames = (tuple(((10 + 600*t)*MS, (swing,)) for t in range(34)), ())
        deadlines = tuple(i*50*MS for i in range(1, 400))
        fixture = Fixture.fight(players,
            (tuple((time, (Command.combat(swing),)) for time, _ in frames[0]), ()), deadlines)
        scheduler, events, hits = reference(fixture, players, 0, frames)
        self.assertEqual(len(hits), 34)
        self.assertEqual(hits[-1][6], 1.)
        self.assertEqual(scheduler.duel.clients[0].weapon, Weapon.EMPTY_HAND)
        self.assertEqual(scheduler.duel.server[0].weapon, Weapon.EMPTY_HAND)
        expected = [event[-1] for event in events
                    if event[1] == WaveStage.GENERATED and event[-1][0] == PacketKind.REPLACE_STACK]
        self.assertEqual([event[2] for event in expected], list(range(1, 33)) + [-1])
        with EventWave(self.library, WaveInputs((fixture,))) as wave:
            wave.advance(len(deadlines), trace=True)
            trace = wave.trace()
        self.assertEqual([packet_native(e.packet) for e in trace
                          if e.stage == WaveStage.GENERATED and e.packet.kind == PacketKind.REPLACE_STACK], expected)

    def test_observed_stack_replacement_and_jump_application(self):
        players = (
            PlayerSetup(ClientMovement((0., 4., 0.), (0., -.0784, 0.), True),
                        PlayerDamageState(blocking=True), Weapon.IRON_SWORD),
            PlayerSetup(ClientMovement((0., 4., 2.5), (0., -.0784, 0.), True)))
        hold = Command.combat(DuelAction(MovementInput(jump=True), yaw=0., pitch=0., attack_presses=3,
                                        right_click=RightClick(held=True)))
        fixture = Fixture.fight(players, (((50*MS, (hold,)),), ()), (50*MS,),
                                impulses=((25*MS, None, 0), (35*MS, (3200, 2000, 0), 0)))
        with EventWave(self.library, WaveInputs((fixture,))) as wave:
            wave.advance(1, trace=True)
            trace = wave.trace()
            state = wave.states()[0].local[0].movement()
        self.assertEqual([r.packet.kind for r in trace if r.stage == WaveStage.APPLIED],
                         [PacketKind.REPLACE_STACK, PacketKind.VELOCITY])
        self.assertFalse(any(r.packet.kind in (PacketKind.SWING, PacketKind.SWORD_USE) for r in trace))
        self.assertEqual(state.jump_ticks, 10)
        self.assertAlmostEqual(state.position[0], .4)
        self.assertAlmostEqual(state.position[1], 4.42)

    def test_wide_policy_frontier(self):
        try:
            import torch
        except ImportError:
            self.skipTest("PyTorch is required for native observation batch checks")
        from learning.combat_space import CombatSpec, PITCH_COUNTS, YAW_COUNTS

        players = (PlayerSetup(ClientMovement((0., 4., 0.), (0., -.08, 0.), True)),
                   PlayerSetup(ClientMovement((0., 4., 2.5), (0., -.08, 0.), True), yaw=180.))
        basic = Fixture.fight(players, (((0, 1),), ((0, 1),)), (0,))
        width = 512
        fixtures = [replace(basic, first_player=i % 2) for i in range(width)]
        spec = CombatSpec(3, 30, 10)
        with EventWave(self.library, WaveInputs(fixtures, policy=spec)) as wave:
            for turn in (0, 1):
                n, meta, obs, mask = wave.ready_policy(1)
                self.assertEqual((n, obs.shape), (width, (width, spec.features)))
                self.assertEqual([(meta[i].arena, meta[i].player) for i in (0, 1, width - 1)],
                                 [(0, turn), (1, 1-turn), (width-1, 1-turn)])
                self.assertTrue((obs[:, 21] == 1.).all())
                choice = torch.zeros((n, 9), dtype=torch.int32)
                choice[:, 0] = YAW_COUNTS.index(0)
                choice[:, 1] = PITCH_COUNTS.index(0)
                choice[:, 6] = mask.sum(1) - 1
                wave.submit_policy(choice)
            self.assertEqual(wave.ready_policy(1)[0], 0)
            end, damage = wave.combat_states()
            self.assertEqual(list(end), [-1] * width)
            self.assertTrue(all(d.health == 19. for d in damage))

    def test_full_v2_batched_rows_and_rolling_budget(self):
        try:
            import torch
        except ImportError:
            self.skipTest("PyTorch is required for native observation batch checks")
        from learning.combat_space import CombatInput, CombatSpec, PITCH_COUNTS, YAW_COUNTS

        for spec in (CombatSpec(3, 30, 20), CombatSpec(1, None, 0), CombatSpec(2, 4, 40)):
            with self.subTest(spec=spec):
                self.check_policy(spec, torch, CombatInput, YAW_COUNTS, PITCH_COUNTS)

    def check_policy(self, spec, torch, input_type, yaw_counts, pitch_counts):
        rng = Random(946)
        deadline = tuple(i * 50 * MS for i in range(1, 30))
        frames = tuple(tuple((i * 47 * MS + p * 11 * MS, 2 if i % 7 == 2 else 0 if i % 7 == 1 else 1)
                             for i in range(32)) for p in range(2))
        # scheduler_for needs command counts only.
        reference_frames = tuple(tuple((time, [None] * n) for time, n in lane) for lane in frames)
        fixtures, references = [], []
        for arena in range(5):
            players = (
                PlayerSetup(ClientMovement((0., 4. if arena != 4 else 4.2, 0.), (0., -.08, .02),
                                           arena != 4, sprint_ticks=600),
                            PlayerDamageState(20.), Weapon.IRON_SWORD, 0., 0.,
                            armor=BEDWARS_ARMOR[arena] if arena % 2 else None),
                PlayerSetup(ClientMovement((.01, 4., 2. + .31*arena), (0., -.08, 0.), True),
                            PlayerDamageState(20., blocking=True), Weapon.DIAMOND_SWORD, 180., 0.,
                            armor=BEDWARS_ARMOR[-arena-1]))
            estimates = ((None, arena * 10.), (arena * 30., None))
            fixture = Fixture.fight(players, frames, deadline, seed=arena, latency_ms=estimates,
                                    first_player=arena % 2, targeting=TargetingYaw.BODY if arena % 2 else TargetingYaw.HEAD,
                                    outbound=(0, (arena % 3) * 24 * MS), inbound=(arena * 17 * MS, 38 * MS))
            fixtures.append(fixture)
            ref = scheduler_for(replace(fixture, frames=reference_frames), players, arena)
            encoder = [input_type(spec), input_type(spec)]
            expected_rows, actions, packets = [], [], []

            def act(p, tick):
                decision = encoder[p].observe(ref.observe(p), ref.feedback(p), latency_ms=estimates[p])
                attack = max(i for i, legal in enumerate(decision.attack_mask) if legal)
                aim = yaw_counts.index(0) if tick < 5 else rng.choice(
                    (0, len(yaw_counts) - 1, yaw_counts.index(0), yaw_counts.index(1)))
                pitch = pitch_counts.index(0) if tick < 5 else rng.choice(
                    (0, len(pitch_counts) - 1, pitch_counts.index(0), pitch_counts.index(-1)))
                use = 0 if tick < 4 else rng.randrange(4)
                action = (aim, pitch, int(tick < 5), rng.randrange(3) if tick > 4 else 0,
                          int(tick % 6 == 3), int(tick < 8), attack, int(tick % 9 == 8), use)
                expected_rows.append((p, decision))
                actions.append(action)
                return encoder[p].apply(action)

            while ref.duel.outcome is None:
                frame = ref.step(act)
                packets.extend((e.time_ns, STAGES[e.stage], e.sequence, e.packet.player, packet_reference(e.packet.payload))
                               for e in frame.packets)
            references.append((expected_rows, actions, packets, ref.duel.outcome.winner))

        blocked = 0
        offsets = [0] * len(fixtures)
        traces = [[] for _ in fixtures]
        with EventWave(self.library, WaveInputs(fixtures, policy=spec)) as wave:
            tried_invalid = False
            while True:
                count, requests, rows, masks = wave.ready_policy(len(deadline), trace=True)
                self.assertTrue(rows.is_contiguous() and masks.is_contiguous())
                self.assertEqual(rows.shape, (count, spec.features))
                self.assertEqual(masks.dtype, torch.bool)
                batch_trace = wave.trace()
                for rec in batch_trace:
                    if rec.stage <= WaveStage.APPLIED:
                        traces[rec.arena].append(rec)
                if not count:
                    break
                choices = torch.empty((count, 9), dtype=torch.int32)
                for i in range(count):
                    r = requests[i]
                    entries, actions, *_ = references[r.arena]
                    p, entry = entries[offsets[r.arena]]
                    self.assertEqual(r.player, p)
                    self.assertEqual(tuple(masks[i].tolist()), entry.attack_mask)
                    torch.testing.assert_close(rows[i], torch.tensor(entry.values), rtol=2e-7, atol=1e-7)
                    self.assertEqual(rows.dtype, torch.float32)
                    blocked += not masks[i, -1]
                    choices[i] = torch.tensor(actions[offsets[r.arena]])
                    offsets[r.arena] += 1
                if not tried_invalid and not masks.all():
                    bad = choices.clone()
                    bad[(~masks[:, -1]).nonzero()[0, 0], 6] = spec.max_attack_presses
                    with self.assertRaisesRegex(ValueError, "legal"):
                        wave.submit_policy(bad, trace=True)
                    tried_invalid = True
                wave.submit_policy(choices, trace=True)
                # The submission appends to the readiness trace; retain the generated events as well.
                for rec in wave.trace()[len(batch_trace):]:
                    if rec.stage <= WaveStage.APPLIED:
                        traces[rec.arena].append(rec)
            outcomes, _ = wave.combat_states()
        self.assertEqual(offsets, [len(entries) for entries, *_ in references])
        for p, (_, _, packets, winner) in enumerate(references):
            native = [(r.time, WaveStage(r.stage), r.sequence, r.packet.player, packet_native(r.packet))
                      for r in traces[p]]
            self.assertEqual(native, packets)
            self.assertEqual(outcomes[p], -1 if winner is None else winner)
        self.assertEqual(bool(blocked), spec.clicks_per_second is not None)
