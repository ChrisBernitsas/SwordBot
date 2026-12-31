"""Differential and width benchmarks for the offline flat-ground event shard."""

import argparse
from dataclasses import replace
from itertools import islice
import json
from pathlib import Path
from random import Random
from statistics import median
from time import perf_counter

from physics.duel import Duel, DuelAction, DuelConfig, PlayerSetup
from physics.movement import ClientMovement, FlatGround, MovementInput, apply_velocity_packet, step_movement
from physics.native_event_wave import (Command, EventWave, Fixture, PacketKind, State, WaveInputs, WaveStage, build,
                                       initial_state)
from physics.scheduler import DuelScheduler, PlayerMovementPacket, SneakAction, SprintAction, Stage
from physics.timing import ClientFrameClock, MS_NS, TickClock, client_frames
from physics.validate_duel import action, read_trace


def setup(seed, ticks):
    rng = Random(seed)
    players = tuple(PlayerSetup(ClientMovement((x, 4., 0.), (0., -.0784, 0.), True), yaw=yaw)
                    for x, yaw in ((-.35, -90.), (.35, 90.)))
    first = seed % 2
    clocks = (ClientFrameClock(TickClock(3 * MS_NS, 17 * MS_NS, jitter_ns=2 * MS_NS), 90 * MS_NS, .07),
              ClientFrameClock(TickClock(24 * MS_NS, 30 * MS_NS, jitter_ns=6 * MS_NS), 100 * MS_NS, .05))
    frames = []
    for i, clock in enumerate(clocks):
        lane = []
        for time, count in client_frames(clock, Random(seed + 170 + i)):
            if time > ticks * 60 * MS_NS:
                break
            commands = []
            for _ in range(count):
                keys = MovementInput(forward=rng.random() < .73, back=rng.random() < .18,
                                     left=rng.random() < .35, right=rng.random() < .31,
                                     jump=rng.random() < .19, sprint=rng.random() < .67, sneak=rng.random() < .18)
                commands.append(Command.input(keys, rng.choice((0., players[i].yaw, rng.uniform(-360., 360.))),
                                              rng.uniform(-80., 80.)))
            lane.append((time, tuple(commands)))
        frames.append(tuple(lane))
    now, deadlines = 0, []
    for _ in range(ticks):
        deadlines.append(now)
        now += rng.randrange(45, 55) * MS_NS
    delays = tuple(tuple(rng.randrange(0, 81) * MS_NS for _ in range(3 * sum(len(c) for _, c in lane)))
                   for lane in frames)
    world = FlatGround(4, rng.choice((.6, .8, .91)))
    return Fixture(initial_state(players), tuple(frames), tuple(deadlines), world, (20 * MS_NS, 37 * MS_NS),
                   first, outbound_delays=delays), players


def server_values(state):
    return (state.feet, state.velocity, state.yaw, state.pitch, state.fall_distance,
            state.on_ground, state.sprinting, state.sneaking)


def native_payload(p):
    if p.kind == PacketKind.MOVEMENT:
        return (p.kind, bool(p.grounded), tuple(p.feet) if p.has_position else None,
                (p.yaw, p.pitch) if p.has_look else None)
    return p.kind, bool(p.flag)


def python_payload(packet):
    if isinstance(packet, PlayerMovementPacket):
        return PacketKind.MOVEMENT, packet.on_ground, packet.feet, packet.look
    if isinstance(packet, SprintAction):
        return PacketKind.SPRINT, packet.active
    if isinstance(packet, SneakAction):
        return PacketKind.SNEAK, packet.active
    return None


class DeadlineClock:
    def __init__(self, times):
        self.phase_ns = times[0]
        self.intervals = [b - a for a, b in zip(times, times[1:])] + [1]

    def interval_after(self, tick, _):
        return self.intervals[tick]


def reference(fixture, players, *, trace=False):
    duel = Duel(*players, config=DuelConfig(floor_height=int(fixture.world.height),
                                          slipperiness=fixture.world.slipperiness,
                                          max_ticks=len(fixture.deadlines)))
    lane_delays = [iter(values) for values in fixture.outbound_delays]
    def delay(packet, _):
        if not packet.to_server:
            return 0
        player = packet.player
        return next(lane_delays[player]) if fixture.outbound_delays[player] else fixture.outbound[player]

    first = fixture.first_player
    scheduler = DuelScheduler(duel, server_clock=DeadlineClock(fixture.deadlines), delay_ns=delay,
                              client_order=(first, 1 - first), mapped_client=False)
    scheduler._client_frames = [iter([(time, len(c)) for time, c in lane] + [(1 << 61, 0)])
                                for lane in fixture.frames]
    scheduler._next_frame = [next(g) for g in scheduler._client_frames]
    commands = [iter(cmd for _, batch in lane for cmd in batch) for lane in fixture.frames]
    def act(player, _):
        cmd = next(commands[player])
        return DuelAction(cmd.controls(), yaw=cmd.yaw, pitch=cmd.pitch, block=bool(cmd.keys & 128))

    ordering, client_states, server_states = [], [], []
    sequences = {}
    for _ in fixture.deadlines:
        frame = scheduler.step(act)
        if not trace:
            continue
        client_states.extend((tick.time_ns, tick.player, tick.state.movement) for tick in frame.clients)
        server_states.append((frame.time_ns, tuple(map(server_values, duel.server))))
        for event in frame.packets:
            payload = python_payload(event.packet.payload)
            if payload is not None:
                index = sequences.setdefault(event.sequence, len(sequences))
                ordering.append((event.time_ns, event.stage, index, event.packet.player, payload))
    final = tuple(c.movement for c in duel.clients), tuple(map(server_values, duel.server))
    return final, (ordering, client_states, server_states)


def state_values(state):
    return tuple(p.movement() for p in state.local), tuple(p.values() for p in state.server)


def assert_same(expected, actual, context):
    if expected != actual:
        raise AssertionError(f"{context}: expected {expected!r}, got {actual!r}")


def interactive(wave, waves, *, trace=False, command_buffer=None, record=None):
    """Drive each next input frontier using only the request's prerecorded replay index."""
    actions = command_buffer if command_buffer is not None else (Command * len(wave.inputs.states))()
    decisions = 0
    while True:
        count, requests = wave.ready(waves, trace=trace)
        if not count:
            if record is not None:
                record.extend(wave.trace())
            return decisions
        for i in range(count):
            actions[i] = wave.inputs.cmds[requests[i].action_index]
        wave.submit(actions, count, trace=trace)
        if record is not None:
            record.extend(wave.trace())
        decisions += count


def differential(library, *, arenas=32, ticks=80):
    scenarios = tuple(setup(seed, ticks) for seed in range(arenas))
    with EventWave(library, WaveInputs([fixture for fixture, _ in scenarios])) as wave:
        first = ticks // 2
        records = []
        for count in (first, ticks - first):
            if count:
                assert_same(arenas * count, wave.advance(count, trace=True), "wave count")
                records.extend(wave.trace())
        outputs = list(map(state_values, wave.states()))
    interactive_rows = []
    with EventWave(library, WaveInputs([fixture for fixture, _ in scenarios])) as wave:
        interactive(wave, ticks, trace=True, record=interactive_rows)
        assert_same(outputs, list(map(state_values, wave.states())), "packed versus interactive final state")
    stage = (Stage.GENERATED, Stage.DELIVERED, Stage.PROCESSED)
    for arena, (fixture, players) in enumerate(scenarios):
        expected, (ordering, client, server) = reference(fixture, players, trace=True)
        rows = [row for row in records if row.arena == arena]
        other_rows = [row for row in interactive_rows if row.arena == arena]
        for i, (a, b) in enumerate(zip(rows, other_rows, strict=True)):
            # Compare parsed values, excluding C ABI alignment padding.
            assert_same((a.time, a.sequence, a.stage, native_payload(a.packet), state_values(a.state)),
                        (b.time, b.sequence, b.stage, native_payload(b.packet), state_values(b.state)),
                        (arena, "input frontier", i))
        actual_order = [(r.time, stage[r.stage], r.sequence, r.packet.player, native_payload(r.packet))
                        for r in rows if r.stage <= WaveStage.PROCESSED]
        for i, (a, b) in enumerate(zip(ordering, actual_order, strict=True)):
            assert_same(a, b, (arena, "packet", i))
        actual_client = [(r.time, r.packet.player, r.state.local[r.packet.player].movement())
                         for r in rows if r.stage == WaveStage.CLIENT_TICK]
        for i, (a, b) in enumerate(zip(client, actual_client, strict=True)):
            assert_same(a, b, (arena, "client", i))
        actual_server = [(r.time, tuple(v.values() for v in r.state.server)) for r in rows
                         if r.stage == WaveStage.SERVER_TICK]
        for i, (a, b) in enumerate(zip(server, actual_server, strict=True)):
            assert_same(a, b, (arena, "server", i))
        assert_same(expected, outputs[arena], (arena, "final"))
    return dict(arenas=arenas, server_waves=arenas * ticks,
                client_steps=sum(row.stage == WaveStage.CLIENT_TICK for row in records),
                packet_stages=sum(row.stage <= WaveStage.PROCESSED for row in records))


def recorded(library, directory):
    files = [path for path in sorted(directory.glob("*-target-*.jsonl"))
             if path.name.startswith(("normal-10hit", "sprint-10hit", "normal-smoke"))]
    if len(files) != 3:
        raise ValueError("expected one smoke and two isolated knockback recordings")
    scenarios, expectations = [], []
    for path in files:
        rows = read_trace(path, 2, "manual")
        target = rows[0]["me"]
        for i, packet in enumerate(rows):
            if packet["type"] != "velocity" or packet["id"] != target:
                continue
            pre = rows[i - 2]
            state = ClientMovement(tuple(pre["me"]["pos"]), tuple(pre["motion"]), True)
            remote = ClientMovement((state.position[0] + 32, 4., state.position[2]), (0., -.0784, 0.), True)
            samples = []
            for row in rows[i + 1:]:
                if row["type"] != "tick" or any(row["keys"].values()):
                    break
                samples.append(row)
                if row["me"]["ground"] and row["motion"][0] == row["motion"][2] == 0:
                    break
            if not samples or not samples[-1]["me"]["ground"] or not pre["me"]["ground"]:
                raise ValueError("expected a passive recording with a settled anchor and landing")
            times = tuple(row["elapsed_ns"] for row in samples)
            commands = tuple((time, (Command.input(MovementInput(), row["me"]["yaw"]),))
                             for time, row in zip(times, samples, strict=True))
            scenarios.append(Fixture(initial_state((PlayerSetup(state), PlayerSetup(remote))),
                                     (commands, ()), times, impulses=((packet["elapsed_ns"], packet["raw"], 0),)))
            state = apply_velocity_packet(state, tuple(packet["raw"]))
            expected = []
            for row in samples:
                state = step_movement(state, MovementInput(), FlatGround(4), yaw=row["me"]["yaw"])
                expected.append(state)
            expectations.append(expected)
    with EventWave(library, WaveInputs(scenarios)) as wave:
        wave.advance(max(map(len, expectations)), trace=True)
        rows = wave.trace()
    for i, expected in enumerate(expectations):
        actual = [row.state.local[0].movement() for row in rows
                  if row.arena == i and row.stage == WaveStage.CLIENT_TICK]
        assert_same(expected, actual, (i, "recording"))
    return dict(trajectories=len(expectations), client_steps=sum(map(len, expectations)))


def active_recorded(library, directory):
    client = read_trace(directory / "duel.ooCy7Gxy" / "oneclient-alt.jsonl", 2, "manual")
    ticks = {row["tick"]: row for row in client if row["type"] == "tick"}
    anchor, count = 666, 475
    first, last = ticks[anchor], ticks[anchor + count]
    starts = {r["seq"] for r in client[first["seq"]:last["seq"]]
              if r["type"] == "action" and r["action"] == "START_SPRINTING"}
    initial = ClientMovement(tuple(first["me"]["pos"]), tuple(first["motion"]), first["me"]["ground"])
    remote = ClientMovement((initial.position[0] + 32, 4., initial.position[2]), (0., -.0784, 0.), True)
    deadlines = tuple(ticks[i]["elapsed_ns"] for i in range(anchor + 1, anchor + count + 1))
    fixtures, expectations = [], []
    for use_wire in (False, True):
        moves, expected, state = [], [], initial
        for i, time in enumerate(deadlines, start=anchor + 1):
            row = ticks[i]
            intent = action(row, (), 0, "key", mapped_client=True)
            controls = intent.movement
            if use_wire and any(ticks[i - 1]["seq"] < seq < row["seq"] for seq in starts):
                controls = replace(controls, sprint=True)
            moves.append((time, (Command.input(controls, intent.yaw, intent.pitch),)))
            state = step_movement(state, controls, FlatGround(4), yaw=intent.yaw)
            expected.append(state)
        expectations.append(expected)
        fixtures.append(Fixture(initial_state((PlayerSetup(initial), PlayerSetup(remote))),
                                (tuple(moves), ()), deadlines))
    with EventWave(library, WaveInputs(fixtures)) as wave:
        wave.advance(count, trace=True)
        rows = wave.trace()
    for scenario, expected in enumerate(expectations):
        actual = [row.state.local[0].movement() for row in rows
                  if row.arena == scenario and row.stage == WaveStage.CLIENT_TICK]
        assert_same(expected, actual, ("active capture", scenario))
    return dict(samples=count, modes=2, exact_client_steps=count * 2, inferred_sprint_edges=len(starts))


def measure(library, widths, ticks, repeat):
    cfg, players = zip(*(setup(seed, ticks) for seed in range(4)), strict=True)
    start = perf_counter()
    for fixture, pair in zip(cfg, players, strict=True):
        reference(fixture, pair)
    python_rate = ticks * len(cfg) / (perf_counter() - start)
    results = []
    for width in widths:
        start = perf_counter()
        bank = WaveInputs(islice((cfg[i % len(cfg)] for i in range(width)), width))
        packed = perf_counter() - start
        samples, snapshot_samples, round_trips, frontiers = [], [], [], []
        for _ in range(repeat):
            with EventWave(library, bank) as wave:
                start = perf_counter()
                actual = wave.advance(ticks)
                samples.append(perf_counter() - start)
                start = perf_counter()
                wave.states()
                snapshot_samples.append(perf_counter() - start)
                assert_same(width * ticks, actual, "benchmark budget")
            with EventWave(library, bank) as wave:
                buffer = (State * width)()
                start = perf_counter()
                actual = 0
                for _ in range(ticks):
                    actual += wave.advance(1)
                    wave.states(buffer)
                round_trips.append(perf_counter() - start)
                assert_same(width * ticks, actual, "round trip budget")
            with EventWave(library, bank) as wave:
                commands = (Command * width)()
                start = perf_counter()
                decisions = interactive(wave, ticks, command_buffer=commands)
                frontiers.append(perf_counter() - start)
                if not decisions:
                    raise AssertionError("expected scheduled input frontiers")
        results.append(dict(width=width, native_ticks_s=width * ticks / median(samples),
                            wave_and_snapshot_ticks_s=width * ticks / median(round_trips),
                            interactive_replay_ticks_s=width * ticks / median(frontiers),
                            pack_ms=packed * 1000, final_snapshot_ms=median(snapshot_samples) * 1000))
    return dict(python_ticks_s=python_rate, widths=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", type=Path, required=True)
    parser.add_argument("--build", action="store_true")
    parser.add_argument("--recordings", type=Path)
    parser.add_argument("--widths", type=int, nargs="+", default=(1, 16, 64, 256, 1024, 4096))
    parser.add_argument("--ticks", type=int, default=96)
    parser.add_argument("--repeat", type=int, default=3)
    args = parser.parse_args()
    if min(*args.widths, args.ticks, args.repeat) < 1:
        parser.error("positive widths, ticks and repeat required")
    if args.build:
        build(args.library)
    result = {"differential": differential(args.library)}
    if args.recordings:
        result["recorded"] = recorded(args.library, args.recordings)
        result["active_recorded"] = active_recorded(args.library, args.recordings)
    result["benchmark"] = measure(args.library, args.widths, args.ticks, args.repeat)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
