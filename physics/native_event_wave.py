"""Offline native movement and tracked-input waves over reusable contiguous buffers."""

import ctypes as c
from dataclasses import dataclass
from enum import IntEnum
from math import isfinite
from pathlib import Path
import subprocess

from physics.duel import TargetingYaw
from physics.movement import ClientMovement, FlatGround, MovementInput

Vec = c.c_double * 3
Spatial = c.c_double * 16
Time = c.c_int64
Int = c.c_int32
_SIZE = 2
_WAVE_ABI = 2
_TRACKING_MODES = {None: 0, TargetingYaw.HEAD: 1, TargetingYaw.BODY: 2}


class PacketKind(IntEnum):
    MOVEMENT = 0
    SPRINT = 1
    SNEAK = 2
    VELOCITY = 3
    TRACK_POSE = 4
    TRACK_FLAGS = 5
    TRACK_HEAD = 6


class WaveStage(IntEnum):
    GENERATED = 0
    DELIVERED = 1
    PROCESSED = 2
    APPLIED = 3
    CLIENT_TICK = 4
    SERVER_TICK = 5
    TARGET_PICK = 6


class Motion(c.Structure):
    _fields_ = [("position", Vec), ("velocity", Vec), ("grounded", Int), ("jump_ticks", Int),
                ("sprint_ticks", Int), ("collided", Int), ("air_sprinting", Int), ("sneaking", Int)]

    @classmethod
    def from_movement(cls, movement):
        air = -1 if movement.air_sprinting is None else int(movement.air_sprinting)
        return cls(Vec(*movement.position), Vec(*movement.velocity), movement.on_ground,
                   movement.jump_ticks, movement.sprint_ticks, movement.horizontal_collision, air, movement.sneaking)

    def movement(self):
        return ClientMovement(tuple(self.position), tuple(self.velocity), bool(self.grounded), self.jump_ticks,
                              self.sprint_ticks, bool(self.collided),
                              None if self.air_sprinting < 0 else bool(self.air_sprinting), bool(self.sneaking))


class Server(c.Structure):
    _fields_ = [("feet", Vec), ("velocity", Vec), ("yaw", c.c_double), ("pitch", c.c_double), ("fall", c.c_double),
                ("grounded", Int), ("sprinting", Int), ("sneaking", Int)]

    def values(self):
        return (tuple(self.feet), tuple(self.velocity), self.yaw, self.pitch, self.fall,
                bool(self.grounded), bool(self.sprinting), bool(self.sneaking))


class State(c.Structure):
    _fields_ = [("local", Motion * _SIZE), ("server", Server * _SIZE)]


class Command(c.Structure):
    _fields_ = [("yaw", c.c_double), ("pitch", c.c_double), ("keys", Int)]

    @classmethod
    def input(cls, control, yaw, pitch=0., *, using_item=False):
        keys = (control.forward, control.back, control.left, control.right, control.jump,
                control.sprint, control.sneak, using_item)
        return cls(yaw, pitch, sum(1 << i for i, held in enumerate(keys) if held))

    def controls(self):
        return MovementInput(*(bool(self.keys & (1 << i)) for i in range(7)))


class Frame(c.Structure):
    _fields_ = [("time", Time), ("first", Int), ("count", Int)]


class Span(c.Structure):
    _fields_ = [("first", Int), ("count", Int)]


class Impulse(c.Structure):
    _fields_ = [("arrival", Time), ("wire", Int * 3), ("player", Int)]


class Plan(c.Structure):
    _fields_ = [("frames", Span * _SIZE), ("deadlines", Span), ("impulses", Span),
                ("outbound_delays", Span * _SIZE), ("inbound_delays", Span * _SIZE),
                ("floor", c.c_double), ("slipperiness", c.c_double),
                ("outbound", Time * _SIZE), ("inbound", Time * _SIZE), ("first_player", Int), ("tracker", Int)]


class Packet(c.Structure):
    _fields_ = [("feet", Vec), ("yaw", c.c_float), ("pitch", c.c_float), ("kind", Int), ("player", Int),
                ("grounded", Int), ("has_position", Int), ("has_look", Int), ("flag", Int)]


class Trace(c.Structure):
    _fields_ = [("time", Time), ("sequence", c.c_int64), ("packet", Packet), ("stage", Int), ("arena", Int), ("state", State)]


class RemoteView(c.Structure):
    _fields_ = [("feet", Vec), ("yaw", c.c_double), ("pitch", c.c_double), ("head", c.c_double),
                ("pose_at", Time), ("grounded", Int), ("sprinting", Int), ("sneaking", Int)]


class Request(c.Structure):
    _fields_ = [("time", Time), ("local", Motion), ("arena", Int), ("player", Int), ("action_index", Int),
                ("remote", RemoteView), ("own_yaw", c.c_double), ("own_pitch", c.c_double), ("has_previous", Int)]


def initial_state(setups):
    locals_, servers = [], []
    for setup in setups:
        movement = setup.movement
        velocity = movement.velocity if setup.server_velocity is None else setup.server_velocity
        locals_.append(Motion.from_movement(movement))
        servers.append(Server(Vec(*movement.position), Vec(*velocity), setup.yaw, setup.pitch, setup.fall_distance,
                              movement.on_ground, movement.sprinting, movement.sneaking))
    return State((Motion * 2)(*locals_), (Server * 2)(*servers))


@dataclass(frozen=True)
class Fixture:
    state: State
    frames: tuple  # each player has (frame time, iterable of logical-tick commands)
    deadlines: tuple
    world: FlatGround = FlatGround(4)
    outbound: tuple = (0, 0)
    first_player: int = 0
    impulses: tuple = ()  # (recorded receipt time, raw S12 vector, target)
    outbound_delays: tuple = ((), ())  # optional pre-seeded samples, one per generated packet
    targeting: TargetingYaw | None = None  # opt in to resident movement-only tracking and picking
    inbound: tuple = (0, 0)
    inbound_delays: tuple = ((), ())  # tracker packets only; prerecorded S12s are already at receipt


def increasing(times, *, tied=False):
    return all(0 <= t < 1 << 61 for t in times) and all(
        a < b or (tied and a == b) for a, b in zip(times, times[1:]))


class WaveInputs:
    """Flatten clocks and actions once, then retain them for each native wave."""

    def __init__(self, fixtures):
        states, plans, frames, cmds, deadlines, impulses, delays = [], [], [], [], [], [], []
        tracked = []
        for arena in fixtures:
            if not 0 < arena.world.slipperiness <= 1 or not isfinite(arena.world.height):
                raise ValueError("invalid flat floor")
            if not arena.deadlines or not increasing(arena.deadlines):
                raise ValueError("expected increasing server deadlines")
            if any(len(lanes) != 2 for lanes in (arena.frames, arena.outbound, arena.outbound_delays,
                                                  arena.inbound, arena.inbound_delays)):
                raise ValueError("expected a frame schedule and link for each client")
            if arena.first_player not in (0, 1) or any(d < 0 or d >= 1 << 61 for d in (*arena.outbound, *arena.inbound)):
                raise ValueError("invalid client order or link timing")
            if not increasing([time for time, _, _ in arena.impulses], tied=True):
                raise ValueError("expected ordered velocity receipts")
            if any(player not in (0, 1) or len(wire) != 3 or any(not -32768 <= q <= 32767 for q in wire)
                   for _, wire, player in arena.impulses):
                raise ValueError("invalid velocity packet")
            if any(not all(isfinite(x) for x in (*p.position, *p.velocity)) or p.position[1] < arena.world.height
                   or p.jump_ticks < 0 or p.sprint_ticks < 0 for p in arena.state.local):
                raise ValueError("invalid initial client movement")
            if any(not all(isfinite(x) for x in (*p.feet, *p.velocity, p.yaw, p.pitch, p.fall))
                   or p.feet[1] < arena.world.height or abs(p.yaw) > 1e6 for p in arena.state.server):
                raise ValueError("invalid initial server movement")
            if arena.targeting not in _TRACKING_MODES:
                raise ValueError("invalid tracker targeting mode")
            tracked.append(arena.targeting is not None)
            if arena.targeting is not None and (
                int(arena.world.height) != arena.world.height or
                any(max(map(abs, p.feet)) > 30_000_000 or abs(p.pitch) > 90 for p in arena.state.server)
            ):
                raise ValueError("tracking requires an integral floor and a valid initial entity pose")
            states.append(arena.state)
            deadline_span = Span(len(deadlines), len(arena.deadlines))
            deadlines.extend(arena.deadlines)
            impulse_span = Span(len(impulses), len(arena.impulses))
            impulses.extend(Impulse(time, (Int * 3)(*wire), player) for time, wire, player in arena.impulses)
            frame_spans, delay_spans = [], []
            for lane, samples in zip(arena.frames, arena.outbound_delays, strict=True):
                if not increasing([time for time, _ in lane]):
                    raise ValueError("expected increasing client frame times")
                frame_spans.append(Span(len(frames), len(lane)))
                upper = 0
                for time, commands in lane:
                    frames.append(Frame(time, len(cmds), len(commands)))
                    if any(not (-1e6 <= x.yaw <= 1e6 and -90 <= x.pitch <= 90) for x in commands):
                        raise ValueError("invalid client orientation")
                    upper += 3 * len(commands)
                    cmds.extend(commands)
                if samples and (len(samples) < upper or any(d < 0 or d >= 1 << 61 for d in samples)):
                    raise ValueError("expected up to three outbound delay samples per command")
                delay_spans.append(Span(len(delays), len(samples)))
                delays.extend(samples)
            inbound_spans = []
            for samples in arena.inbound_delays:
                if samples and (len(samples) < 3 * len(arena.deadlines)
                                or any(d < 0 or d >= 1 << 61 for d in samples)):
                    raise ValueError("expected up to three inbound delay samples per server tick")
                inbound_spans.append(Span(len(delays), len(samples)))
                delays.extend(samples)
            plans.append(Plan((Span * 2)(*frame_spans), deadline_span, impulse_span, (Span * 2)(*delay_spans),
                              (Span * 2)(*inbound_spans), arena.world.height, arena.world.slipperiness,
                              (Time * 2)(*arena.outbound), (Time * 2)(*arena.inbound),
                              arena.first_player, _TRACKING_MODES[arena.targeting]))
        self.visible = bool(tracked) and all(tracked)
        self.states = (State * len(states))(*states)
        self.plans = (Plan * len(plans))(*plans)
        self.frames = (Frame * len(frames))(*frames)
        self.cmds = (Command * len(cmds))(*cmds)
        self.deadlines = (Time * len(deadlines))(*deadlines)
        self.impulses = (Impulse * len(impulses))(*impulses)
        self.delays = (Time * len(delays))(*delays)


class EventWave:
    def __init__(self, library, inputs):
        self.lib = lib = c.CDLL(str(Path(library).resolve()))
        abi = getattr(lib, "swordbot_wave_abi", None)
        if abi is None or abi() != _WAVE_ABI:
            raise ValueError("rebuild the native event-wave library for this checkout")
        lib.swordbot_wave_new.argtypes = [c.POINTER(State), c.POINTER(Plan), c.c_size_t]
        lib.swordbot_wave_new.restype = c.c_void_p
        lib.swordbot_wave_delete.argtypes = [c.c_void_p]
        lib.swordbot_wave_delete.restype = None
        lib.swordbot_wave_advance.argtypes = [c.c_void_p, c.POINTER(Frame), c.POINTER(Command), c.POINTER(Time),
                                             c.POINTER(Impulse), c.POINTER(Time), Int, Int]
        lib.swordbot_wave_advance.restype = c.c_int64
        lib.swordbot_wave_ready.argtypes = [c.c_void_p, c.POINTER(Frame), c.POINTER(Time), c.POINTER(Impulse),
                                           c.POINTER(Time), Int, Int, c.POINTER(c.POINTER(Request)),
                                           c.POINTER(c.POINTER(Spatial))]
        lib.swordbot_wave_ready.restype = c.c_int64
        lib.swordbot_wave_submit.argtypes = [c.c_void_p, c.POINTER(Command), c.POINTER(Time), c.c_size_t, Int]
        lib.swordbot_wave_submit.restype = Int
        lib.swordbot_wave_states.argtypes = [c.c_void_p, c.POINTER(State)]
        lib.swordbot_wave_states.restype = None
        lib.swordbot_wave_trace.argtypes = [c.c_void_p, c.POINTER(c.c_size_t)]
        lib.swordbot_wave_trace.restype = c.POINTER(Trace)
        self.inputs = inputs
        self.handle = lib.swordbot_wave_new(inputs.states, inputs.plans, len(inputs.states))
        if self.handle is None:
            raise MemoryError("could not allocate native movement shard")

    def close(self):
        if self.handle is not None:
            self.lib.swordbot_wave_delete(self.handle)
            self.handle = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def advance(self, waves, *, trace=False):
        if self.handle is None or not 0 < waves < 1 << 31:
            raise ValueError("expected open shard and positive server-wave count")
        data = self.inputs
        count = self.lib.swordbot_wave_advance(self.handle, data.frames, data.cmds, data.deadlines, data.impulses,
                                               data.delays, waves, trace)
        self._check_count(count)
        return count

    def _check_count(self, count):
        if count == -2:
            raise RuntimeError("submit all ready actions before advancing the shard")
        if count < 0:
            self.close()
            raise MemoryError("native movement shard failed during advance")

    def ready(self, server_limit, *, trace=False):
        """Return borrowed local input rows, valid until submit or close."""
        count, requests, _ = self._ready(server_limit, trace)
        return count, requests

    def ready_visible(self, server_limit, *, trace=False):
        """Return count, request rows and dense v2 spatial rows in the same order."""
        if not self.inputs.visible:
            raise ValueError("visible batches require tracking in every arena")
        return self._ready(server_limit, trace)

    def _ready(self, server_limit, trace):
        if self.handle is None or not 0 < server_limit < 1 << 31:
            raise ValueError("expected open shard and a positive absolute server limit")
        data = self.inputs
        output = c.POINTER(Request)()
        features = c.POINTER(Spatial)()
        count = self.lib.swordbot_wave_ready(self.handle, data.frames, data.deadlines, data.impulses, data.delays,
                                             server_limit, trace, c.byref(output), c.byref(features))
        self._check_count(count)
        return count, output, features

    def submit(self, actions, count=None, *, trace=False):
        if self.handle is None:
            raise ValueError("shard is closed")
        if count is None:
            count = len(actions)
        if not isinstance(actions, c.Array) or getattr(actions, "_type_", None) is not Command:
            raise TypeError("expected a contiguous array of native commands")
        if not 0 < count <= len(actions):
            raise ValueError("count outside the supplied command buffer")
        result = self.lib.swordbot_wave_submit(self.handle, actions, self.inputs.delays, count, trace)
        self._check_count(result)
        if not result:
            raise ValueError("submit exactly one valid action for each pending request")

    def states(self, output=None):
        if self.handle is None:
            raise ValueError("shard is closed")
        expected = State * len(self.inputs.states)
        if output is None:
            output = expected()
        if not isinstance(output, expected):
            raise ValueError("state buffer does not match the shard")
        self.lib.swordbot_wave_states(self.handle, output)
        return output

    def trace(self):
        if self.handle is None:
            raise ValueError("shard is closed")
        size = c.c_size_t()
        pointer = self.lib.swordbot_wave_trace(self.handle, c.byref(size))
        return tuple(Trace.from_buffer_copy(pointer[i]) for i in range(size.value))


def build(output):
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    source = Path(__file__).parent / "native" / "event_wave.cpp"
    subprocess.run(["c++", "-std=c++20", "-O3", "-ffp-contract=off", "-shared",
                    "-fPIC", str(source), str(source.with_name("combat_observation.cpp")),
                    str(source.with_name("targeting.cpp")), "-o", str(output)], check=True)
    return output
