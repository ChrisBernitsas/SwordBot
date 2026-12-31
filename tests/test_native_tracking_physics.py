from dataclasses import replace
from pathlib import Path
from random import Random
import shutil
from tempfile import TemporaryDirectory
import unittest

from learning.combat_space import relative_features
from physics.duel import Duel, DuelAction, DuelConfig, PlayerSetup, TargetingYaw
from physics.event_wave_benchmark import DeadlineClock, native_payload, python_payload, setup, state_values
from physics.geometry import player_bounds
from physics.movement import ClientMovement, MovementInput
from physics.native_event_wave import Command, EventWave, Fixture, PacketKind, WaveInputs, WaveStage, build, initial_state
from physics.scheduler import DuelScheduler, OwnSprintFlag, OwnSprintSpeed, Stage
from physics.targeting import ClientTarget, ClientView, PickKind, pick_player
from physics.tracking import RemoteFlags, RemoteHead, RemotePose


def sent(packet):
    if isinstance(packet, RemotePose):
        return PacketKind.TRACK_POSE, packet.coordinates, packet.look, packet.on_ground, packet.absolute
    if isinstance(packet, RemoteFlags):
        return PacketKind.TRACK_FLAGS, packet.sprinting, packet.sneaking
    if isinstance(packet, RemoteHead):
        return PacketKind.TRACK_HEAD, packet.yaw
    if isinstance(packet, (OwnSprintFlag, OwnSprintSpeed)):
        return (PacketKind.OWN_SPRINT_FLAG if isinstance(packet, OwnSprintFlag) else PacketKind.OWN_SPRINT_SPEED), packet.active
    return python_payload(packet)


def received(packet):
    if packet.kind == PacketKind.TRACK_POSE:
        return (packet.kind, tuple(map(int, packet.feet)), (int(packet.yaw), int(packet.pitch))
                if packet.has_look else None, bool(packet.grounded), bool(packet.has_position))
    if packet.kind == PacketKind.TRACK_FLAGS:
        return packet.kind, bool(packet.flag & 1), bool(packet.flag & 2)
    if packet.kind == PacketKind.TRACK_HEAD:
        return packet.kind, int(packet.yaw)
    if packet.kind in (PacketKind.OWN_SPRINT_FLAG, PacketKind.OWN_SPRINT_SPEED):
        return packet.kind, bool(packet.flag)
    return native_payload(packet)


def reference(fixture, players):
    duel = Duel(*players, config=DuelConfig(floor_height=int(fixture.world.height), targeting_yaw=fixture.targeting,
                                          max_ticks=len(fixture.deadlines), slipperiness=fixture.world.slipperiness))
    inputs, picks, events = [], [], []
    last = [None, None]
    tapes = [iter(c for _, commands in lane for c in commands) for lane in fixture.frames]
    delay_tapes = {(i, direction): iter(values) if values else None
                   for direction, lanes in ((True, fixture.outbound_delays), (False, fixture.inbound_delays))
                   for i, values in enumerate(lanes)}

    def delay(packet, _):
        tape = delay_tapes[packet.player, packet.to_server]
        if tape is not None:
            return next(tape)
        return (fixture.outbound if packet.to_server else fixture.inbound)[packet.player]

    first = fixture.first_player
    scheduler = DuelScheduler(duel, server_clock=DeadlineClock(fixture.deadlines), delay_ns=delay,
                              client_order=(first, 1-first), client_feedback=True)
    scheduler._client_frames = [iter([(time, len(cmd)) for time, cmd in lane] + [(1 << 61, 0)])
                                for lane in fixture.frames]
    scheduler._next_frame = [next(lane) for lane in scheduler._client_frames]

    def action(player, _):
        cmd = next(tapes[player])
        obs = scheduler.observe(player)
        feedback = scheduler.feedback(player)
        local, remote = obs.own, obs.opponent
        previous = last[player]
        delta = tuple(a - b for a, b in zip(remote.feet, previous or remote.feet))
        dx = tuple(a - b for a, b in zip(remote.feet, local.movement.position))
        features = relative_features((*dx, *local.movement.velocity, *delta, local.yaw, remote.yaw, remote.head_yaw))
        inputs.append((feedback.time_ns, player, local.movement, remote.feet, remote.yaw, remote.pitch,
                       remote.head_yaw, remote.on_ground, remote.sprinting, remote.sneaking,
                       -1 if feedback.pose_at is None else feedback.pose_at,
                       local.yaw, local.pitch, previous is not None, features))
        yaw = local.head_yaw if fixture.targeting == TargetingYaw.HEAD else cmd.yaw
        pick = pick_player(ClientView(local.movement.position, yaw, cmd.pitch, local.movement.eye_height),
                           ClientTarget(1-player, player_bounds(remote.feet)), floor_height=fixture.world.height)
        picks.append((feedback.time_ns, player, pick.kind, pick.point))
        last[player] = remote.feet
        return DuelAction(cmd.controls(), yaw=cmd.yaw, pitch=cmd.pitch)

    for _ in fixture.deadlines:
        frame = scheduler.step(action)
        events.extend((e.time_ns, e.stage, e.sequence, e.packet.player, sent(e.packet.payload)) for e in frame.packets)
    return inputs, picks, events


@unittest.skipUnless(shutil.which("c++"), "native prototype requires a C++ compiler")
class ResidentTrackingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.library = build(Path(directory.name) / "wave.so")

    def check_wave(self, scenarios):
        fixtures, pairs = zip(*scenarios, strict=True)
        expected = [reference(fixture, players) for fixture, players in zip(fixtures, pairs, strict=True)]
        limit = len(fixtures[0].deadlines)
        indices = [0] * len(fixtures)
        cmds = (Command * len(fixtures))()
        records = []
        with EventWave(self.library, WaveInputs(fixtures)) as wave:
            while True:
                count, requests, spatial = wave.ready_visible(limit, trace=True)
                for i in range(count):
                    r, row = requests[i], spatial[i]
                    remote = r.remote
                    obs = expected[r.arena][0][indices[r.arena]]
                    indices[r.arena] += 1
                    self.assertEqual((r.time, r.player, r.local.movement(), tuple(remote.feet), remote.yaw,
                        remote.pitch, remote.head, remote.grounded, remote.sprinting, remote.sneaking,
                        remote.pose_at, r.own_yaw, r.own_pitch, bool(r.has_previous)), obs[:-1])
                    for actual, want in zip(row, obs[-1], strict=True):
                        self.assertAlmostEqual(actual, want, places=12)
                    cmds[i] = wave.inputs.cmds[r.action_index]
                if count:
                    wave.submit(cmds, count, trace=True)
                records.extend(wave.trace())
                if not count:
                    break
            final = [state_values(s) for s in wave.states()]
        with EventWave(self.library, WaveInputs(fixtures)) as wave:
            wave.advance(limit, trace=True)
            self.assertEqual([state_values(s) for s in wave.states()], final)
            packed = wave.trace()
        self.assertEqual(indices, [len(e[0]) for e in expected])
        kinds = tuple(PickKind)
        stages = (Stage.GENERATED, Stage.DELIVERED, Stage.PROCESSED, Stage.APPLIED)
        breakdown = set()
        for i, (_, picks, events) in enumerate(expected):
            for trace in (records, packed):
                group = [r for r in trace if r.arena == i]
                self.assertEqual([(r.time, r.packet.player, kinds[r.packet.flag],
                                   tuple(r.packet.feet) if r.packet.has_position else None) for r in group
                                  if r.stage == WaveStage.TARGET_PICK], picks)
                actual = [(r.time, stages[r.stage], r.sequence, r.packet.player, received(r.packet))
                          for r in group if r.stage <= WaveStage.APPLIED]
                self.assertEqual(actual, events)
                breakdown.update(row[4][0] for row in actual)
        return expected, breakdown

    def test_tracking_fifo_interpolation_and_spatial_rows(self):
        scenarios = []
        for seed in range(6):
            fixture, players = setup(seed, 86)
            rng = Random(630 + seed)
            delays = (tuple(rng.randrange(0, 100_000_000) for _ in range(3*len(fixture.deadlines))), ())
            fixtures = replace(fixture, targeting=(TargetingYaw.HEAD, TargetingYaw.BODY)[seed % 2],
                               inbound=(0, 25_000_000 if seed % 3 else 0), inbound_delays=delays)
            scenarios.append((fixtures, players))
        expected, events = self.check_wave(scenarios)
        self.assertTrue({PacketKind.TRACK_POSE, PacketKind.TRACK_HEAD, PacketKind.TRACK_FLAGS} <= events)
        self.assertGreater(sum(len(rows[0]) for rows in expected), 950)

    def test_stationary_heartbeat_and_forced_absolute(self):
        players = tuple(PlayerSetup(ClientMovement(feet, (0., -.0784, 0.), True))
                        for feet in ((0., 4., 0.), (0., 4., 3.)))
        command = Command.input(MovementInput(), 0.)
        times = tuple(i * 50_000_000 for i in range(804))
        fixture = Fixture(initial_state(players), (((0, (command,)), (times[-1], (command,))), ()),
                          times, targeting=TargetingYaw.BODY)
        expected, _ = self.check_wave([(fixture, players)])
        packets = [payload for _, stage, _, _, payload in expected[0][2]
                   if stage == Stage.GENERATED and payload[0] == PacketKind.TRACK_POSE]
        self.assertEqual(sum(payload[-1] for payload in packets), 2)
        self.assertGreater(sum(p[1] == (0, 0, 0) and p[2] is None for p in packets), 20)

    def test_yaw_profiles_and_reach_edges(self):
        scenarios = []
        for mode in (TargetingYaw.HEAD, TargetingYaw.BODY):
            for x, z in ((0., 3.375), (0., 3.40625), (.375, 2.5), (.40625, 2.5)):
                players = tuple(PlayerSetup(ClientMovement(feet, (0., -.0784, 0.), True))
                                for feet in ((0., 4., 0.), (x, 4., z)))
                aim = Command.input(MovementInput(), 0.)
                flick = Command.input(MovementInput(), 60.)
                down = Command.input(MovementInput(), 0., 80.)
                fixture = Fixture(initial_state(players), (((0, (aim, flick, aim, down)),), ()),
                                  (0, 50_000_000), targeting=mode)
                scenarios.append((fixture, players))
        expected, _ = self.check_wave(scenarios)
        hits = [[kind is PickKind.ENTITY for _, _, kind, _ in rows[1]] for rows in expected]
        self.assertEqual([h[0] for h in hits], [True, False, True, False]*2)
        self.assertEqual(hits[0], [True, True, False, False])
        self.assertEqual(hits[4], [True, False, True, False])


if __name__ == "__main__":
    unittest.main()
