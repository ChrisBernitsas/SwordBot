"""Offline native event waves, combat and V2 batches over reusable contiguous buffers."""

from array import array
import ctypes as c
from dataclasses import astuple, dataclass
from enum import IntEnum
from math import isfinite
from pathlib import Path
from random import Random
import subprocess

from physics.combat_rules import CombatRules, VANILLA
from physics.damage import ProtectionRandom, Weapon
from physics.duel import TargetingYaw
from physics.equipment import ArmorMaterial
from physics.movement import ClientMovement, FlatGround, MovementInput
from physics.terrain import Terrain
from physics.terrain_observation import patch_width, voxel_width

Vec = c.c_double * 3
Spatial = c.c_double * 16
Time = c.c_int64
Int = c.c_int32
_SIZE = 2
_WAVE_ABI = 12
LEGACY_WIDTH = 99
_WEAPONS = tuple(Weapon)
_MATERIALS = (None, *ArmorMaterial)
_TRACKING_MODES = {None: 0, TargetingYaw.HEAD: 1, TargetingYaw.BODY: 2}


class PacketKind(IntEnum):
    MOVEMENT = 0
    SPRINT = 1
    SNEAK = 2
    VELOCITY = 3
    TRACK_POSE = 4
    TRACK_FLAGS = 5
    TRACK_HEAD = 6
    SELECT = 7
    SWORD_USE = 8
    SWING = 9
    ATTACK = 10
    OWN_HURT = 11
    REMOTE_HURT = 12
    HEALTH = 13
    REMOTE_SWING = 14
    REPLACE_STACK = 15
    OWN_SPRINT_FLAG = 16
    OWN_SPRINT_SPEED = 17


class WaveStage(IntEnum):
    GENERATED = 0
    DELIVERED = 1
    PROCESSED = 2
    APPLIED = 3
    CLIENT_TICK = 4
    SERVER_TICK = 5
    TARGET_PICK = 6
    HIT_RESULT = 7


class Deadline(IntEnum):
    OPEN = 0
    LEGACY_TIMEOUT = 1
    TRUNCATE = 2


class NativeEnd(IntEnum):
    RUNNING = 0
    DEATH = 1
    VOID = 2
    TIMEOUT = 3
    TRUNCATED = 4


class Tile(c.Structure):
    _fields_ = [(name, Int) for name in ("x_min", "y_min", "z_min", "x_max", "y_max", "z_max")]


class Motion(c.Structure):
    _fields_ = [("position", Vec), ("velocity", Vec), ("grounded", Int), ("jump_ticks", Int),
                ("sprint_ticks", Int), ("collided", Int), ("air_sprinting", Int), ("sneaking", Int),
                ("sprint_flag", Int), ("sprint_speed", Int)]

    @classmethod
    def from_movement(cls, movement):
        air = -1 if movement.air_sprinting is None else int(movement.air_sprinting)
        return cls(Vec(*movement.position), Vec(*movement.velocity), movement.on_ground,
                   movement.jump_ticks, movement.sprint_ticks, movement.horizontal_collision, air, movement.sneaking,
                   -1 if movement.sprint_flag is None else movement.sprint_flag,
                   -1 if movement.sprint_speed is None else movement.sprint_speed)

    def movement(self):
        return ClientMovement(tuple(self.position), tuple(self.velocity), bool(self.grounded), self.jump_ticks,
                              self.sprint_ticks, bool(self.collided),
                              None if self.air_sprinting < 0 else bool(self.air_sprinting), bool(self.sneaking),
                              None if self.sprint_flag < 0 else bool(self.sprint_flag),
                              None if self.sprint_speed < 0 else bool(self.sprint_speed))


class Server(c.Structure):
    _fields_ = [("feet", Vec), ("velocity", Vec), ("yaw", c.c_double), ("pitch", c.c_double), ("fall", c.c_double),
                ("grounded", Int), ("sprinting", Int), ("sneaking", Int)]

    def values(self):
        return (tuple(self.feet), tuple(self.velocity), self.yaw, self.pitch, self.fall,
                bool(self.grounded), bool(self.sprinting), bool(self.sneaking))


class State(c.Structure):
    _fields_ = [("local", Motion * _SIZE), ("server", Server * _SIZE)]


class Command(c.Structure):
    _fields_ = [("yaw", c.c_double), ("pitch", c.c_double), ("keys", Int), ("attack", Int),
                ("held", Int), ("selection", Int), ("right_presses", Int), ("right_held", Int), ("release", Int)]

    @classmethod
    def input(cls, control, yaw, pitch=0., *, using_item=False):
        keys = (control.forward, control.back, control.left, control.right, control.jump,
                control.sprint, control.sneak, using_item)
        return cls(yaw, pitch, sum(1 << i for i, held in enumerate(keys) if held), 0, 0, -1, -1, 0, -1)

    @classmethod
    def combat(cls, action):
        """Pack explicit angles and the flat-ground combat action."""
        from physics.duel import validate_action
        validate_action(action)
        if action.yaw is None or action.pitch is None:
            raise ValueError("native absolute commands require explicit angles")
        cmd = cls.input(action.movement, action.yaw, action.pitch, using_item=action.block)
        cmd.attack = action.attack_presses
        cmd.held = action.attack_held
        cmd.selection = -1 if action.weapon is None else _WEAPONS.index(action.weapon)
        cmd.release = -1 if action.use_released is None else int(action.use_released)
        if action.right_click is not None:
            cmd.right_presses = action.right_click.presses
            cmd.right_held = action.right_click.held
        return cmd

    def controls(self):
        return MovementInput(*(bool(self.keys & (1 << i)) for i in range(7)))


class Damage(c.Structure):
    _fields_ = [("health", c.c_double), ("maximum", c.c_double), ("last", c.c_double), ("resistance", Int),
                ("max_resistance", Int), ("hurt", Int), ("armor", Int), ("blocking", Int), ("protection_epf", Int)]

    @classmethod
    def from_setup(cls, setup):
        d = setup.damage
        return cls(d.health, d.max_health, d.last_damage, d.hurt_resistant_time, d.max_hurt_resistant_time,
                   d.hurt_time, d.armor_points if setup.armor is None else setup.armor.points, d.blocking, d.protection_epf)

    def values(self):
        return tuple(getattr(self, key) for key, _ in self._fields_)


class RandomState(c.Structure):
    _fields_ = [("state", c.c_uint32 * 624), ("index", Int)]

    @classmethod
    def from_random(cls, rng):
        values = rng.getstate()[1]
        native = array("I", values)
        return cls.from_buffer_copy(native)



class PolicySpec(c.Structure):
    _fields_ = [("attacks", Int), ("cps", Int), ("history", Int)]


class CombatSeed(c.Structure):
    _fields_ = [("damage", Damage * 2), ("weapon", Int * 2), ("armor", (Int * 4) * 2), ("sharpness", Int * 2), ("random", RandomState), ("protection_random", c.c_uint64), ("latency_ms", (c.c_double * 2) * 2), ("jitter", (Time * 2) * 2)]

    @classmethod
    def from_setups(cls, setups, seed, latency_ms, jitter):
        if len(latency_ms) != 2 or any(len(pair) != 2 for pair in latency_ms) or any(
            value is not None and (not isfinite(value) or value < 0) for pair in latency_ms for value in pair
        ):
            raise ValueError("latency estimates must be nonnegative milliseconds or unknown")
        slots = ((Int * 4)(*([-1] * 4 if setup.armor is None else
                             [_MATERIALS.index(piece) for piece in setup.armor.slots])) for setup in setups)
        return cls((Damage * 2)(*(Damage.from_setup(setup) for setup in setups)),
                   (Int * 2)(*(_WEAPONS.index(setup.weapon) for setup in setups)), ((Int * 4) * 2)(*slots),
                   (Int * 2)(*(setup.sharpness for setup in setups)), RandomState.from_random(Random(seed)),
                   ProtectionRandom(seed).state,
                   ((c.c_double * 2) * 2)(*((c.c_double * 2)(*(-1 if x is None else x for x in pair))
                                           for pair in latency_ms)), ((Time * 2) * 2)(*((Time * 2)(*pair) for pair in jitter)))


class LinkRandom(c.Structure):
    _fields_ = [("lanes", (RandomState * 3) * 2)]

    @classmethod
    def from_streams(cls, streams):
        return cls(((RandomState * 3) * 2)(*((RandomState * 3)(*(RandomState.from_random(rng) for rng in lane))
                                           for lane in streams)))


class Frame(c.Structure):
    _fields_ = [("time", Time), ("first", Int), ("count", Int)]


class Span(c.Structure):
    _fields_ = [("first", Int), ("count", Int)]


class Impulse(c.Structure):
    _fields_ = [("arrival", Time), ("wire", Int * 3), ("player", Int), ("replacement", Int)]


class NativeCombatRules(c.Structure):
    _fields_ = [(name, c.c_double) for name in (
        "horizontal", "vertical", "sprint_horizontal", "sprint_vertical", "vertical_limit",
        "horizontal_divisor", "vertical_divisor",
    )] + [("immunity_ticks", Int), ("unbreakable_equipment", Int), ("synchronize_blocking", Int)]


class Plan(c.Structure):
    _fields_ = [("frames", Span * _SIZE), ("deadlines", Span), ("impulses", Span),
                ("outbound_delays", Span * _SIZE), ("inbound_delays", Span * _SIZE), ("swing_delays", Span * _SIZE),
                ("platforms", Span), ("floor", c.c_double), ("slipperiness", c.c_double), ("void_y", c.c_double),
                ("outbound", Time * _SIZE), ("inbound", Time * _SIZE), ("first_player", Int), ("tracker", Int), ("combat", Int), ("terrain", Int), ("end", Int),
                ("combat_rules", NativeCombatRules)]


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
                ("remote", RemoteView), ("own_yaw", c.c_double), ("own_pitch", c.c_double), ("has_previous", Int),
                ("health", c.c_double), ("head", c.c_double),
                *((name, Int) for name in ("own_weapon", "remote_weapon", "own_hurt", "remote_hurt",
                                          "blocking", "remote_blocking", "miss", "right_delay",
                                          "sent_sprint", "sent_sneak", "replaced"))]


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
    frames: tuple  # each player has (frame time, commands), or (frame time, tick count) for V2
    deadlines: tuple
    world: FlatGround | Terrain = FlatGround(4)
    outbound: tuple = (0, 0)
    first_player: int = 0
    impulses: tuple = ()  # (receipt time, raw S12 or None for a substituted stack, player)
    outbound_delays: tuple = ((), ())  # optional pre-seeded samples, one per generated packet
    targeting: TargetingYaw | None = None  # opt in to resident movement-only tracking and picking
    inbound: tuple = (0, 0)
    inbound_delays: tuple = ((), ())
    swing_delays: tuple = ((), ())  # optional separate S0B delay RNG; shares inbound FIFO
    combat: CombatSeed | None = None

    link_random: LinkRandom | None = None
    end: Deadline = Deadline.LEGACY_TIMEOUT
    combat_rules: CombatRules = VANILLA

    @classmethod
    def fight(cls, setups, frames, deadlines, *, seed=0, latency_ms=((None, None), (None, None)),
              jitter=((0, 0), (0, 0)), **kwargs):
        kwargs.setdefault("targeting", TargetingYaw.HEAD)
        return cls(initial_state(setups), frames, deadlines, combat=CombatSeed.from_setups(setups, seed, latency_ms, jitter), **kwargs)


def increasing(times, *, tied=False):
    return all(0 <= t < 1 << 61 for t in times) and all(
        a < b or (tied and a == b) for a, b in zip(times, times[1:]))


class WaveInputs:
    """Flatten clocks and actions once, then retain them for each native wave."""

    def __init__(self, fixtures, *, policy=None):
        if policy is not None:
            from learning.combat_space import CombatSpec
            if not isinstance(policy, CombatSpec) or (policy.clicks_per_second or 0) >= 1 << 31:
                raise ValueError("expected a v2 combat spec with a supported CPS limit")
        self.policy = policy
        self.policy_spec = PolicySpec() if policy is None else PolicySpec(
            policy.max_attack_presses, policy.clicks_per_second or 0, policy.history)
        states, plans, frames, cmds, deadlines, impulses, delays = [], [], [], [], [], [], []
        tracked, combat_seeds = [], []
        action_count = 0
        rngs, tiles = [], []
        for arena in fixtures:
            terrain = arena.world if isinstance(arena.world, Terrain) else None
            spawn = terrain.admits_spawn if terrain is not None else lambda p: p[1] >= arena.world.height
            if not isinstance(arena.end, Deadline):
                raise ValueError("invalid native deadline mode")
            platform_span = Span(len(tiles), len(terrain.solids) if terrain is not None else 0)
            if terrain is not None:
                tiles.extend(Tile(*b.minimum, *b.maximum) for b in terrain.solids)
            if not 0 < arena.world.slipperiness <= 1 or not isfinite(arena.world.height):
                raise ValueError("invalid flat floor")
            if not arena.deadlines or not increasing(arena.deadlines):
                raise ValueError("expected increasing server deadlines")
            if any(len(lanes) != 2 for lanes in (arena.frames, arena.outbound, arena.outbound_delays,
                                                  arena.inbound, arena.inbound_delays, arena.swing_delays)):
                raise ValueError("expected a frame schedule and link for each client")
            if arena.first_player not in (0, 1) or any(d < 0 or d >= 1 << 61 for d in (*arena.outbound, *arena.inbound)):
                raise ValueError("invalid client order or link timing")
            if not increasing([time for time, _, _ in arena.impulses], tied=True):
                raise ValueError("expected ordered velocity receipts")
            if any(player not in (0, 1)
                   or (wire is None and arena.combat is None)
                   or (wire is not None and (len(wire) != 3 or any(not -32768 <= q <= 32767 for q in wire)))
                   for _, wire, player in arena.impulses):
                raise ValueError("invalid velocity packet")
            if any(not all(isfinite(x) for x in (*p.position, *p.velocity)) or not spawn(tuple(p.position))
                   or p.jump_ticks < 0 or p.sprint_ticks < 0 for p in arena.state.local):
                raise ValueError("invalid initial client movement")
            if any(not all(isfinite(x) for x in (*p.feet, *p.velocity, p.yaw, p.pitch, p.fall))
                   or not spawn(tuple(p.feet)) or abs(p.yaw) > 1e6 for p in arena.state.server):
                raise ValueError("invalid initial server movement")
            if arena.targeting not in _TRACKING_MODES:
                raise ValueError("invalid tracker targeting mode")
            if policy is not None and arena.combat is None:
                raise ValueError("v2 decision batches require native combat in every arena")
            if arena.combat is not None:
                if arena.targeting is None:
                    raise ValueError("native combat requires tracked clients")
                for i, d in enumerate(arena.combat.damage):
                    armor = tuple(arena.combat.armor[i])
                    if (not all(map(isfinite, (d.health, d.maximum, d.last))) or not 0 < d.health <= d.maximum
                        or not 0 <= d.armor <= 20 or min(d.resistance, d.max_resistance, d.hurt) < 0
                        or not 0 <= arena.combat.weapon[i] < len(_WEAPONS)
                        or (armor != (-1,) * 4 and not all(0 <= piece < len(_MATERIALS) for piece in armor))
                        or (d.blocking and arena.combat.weapon[i] == 0)):
                        raise ValueError("invalid native initial combat state")
                if not 0 <= arena.combat.random.index <= 624:
                    raise ValueError("invalid overlap random index")
            if arena.combat is not None:
                if any(not 0 <= j < 1 << 60 for lane in arena.combat.jitter for j in lane):
                    raise ValueError("invalid link jitter")
                if any(j for lane in arena.combat.jitter for j in lane) and arena.link_random is None:
                    raise ValueError("jitter requires seeded link streams")
            rngs.append(arena.link_random)
            combat_seeds.append(arena.combat or CombatSeed())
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
            impulses.extend(Impulse(time, (Int * 3)(*(wire or (0, 0, 0))), player, wire is None)
                            for time, wire, player in arena.impulses)
            frame_spans, delay_spans = [], []
            for lane, samples in zip(arena.frames, arena.outbound_delays, strict=True):
                if not increasing([time for time, _ in lane]):
                    raise ValueError("expected increasing client frame times")
                frame_spans.append(Span(len(frames), len(lane)))
                upper = 0
                for time, commands in lane:
                    if policy is not None and type(commands) is int:
                        if not 0 <= commands < 1 << 31:
                            raise ValueError("invalid number of logical ticks in client frame")
                        count = commands
                    else:
                        if any(not (-1e6 <= x.yaw <= 1e6 and -90 <= x.pitch <= 90) for x in commands):
                            raise ValueError("invalid client orientation")
                        if arena.combat and any(not (0 <= x.attack <= 3 and 0 <= x.held <= 1
                                                      and -1 <= x.selection < len(_WEAPONS)
                                                      and -1 <= x.right_presses <= 3 and 0 <= x.right_held <= 1
                                                      and -1 <= x.release <= 1) for x in commands):
                            raise ValueError("invalid native combat input")
                        count = len(commands)
                        if policy is None:
                            cmds.extend(commands)
                    if action_count + count >= 1 << 31:
                        raise ValueError("too many logical client ticks in the shard")
                    frames.append(Frame(time, action_count, count))
                    action_count += count
                    upper += 3 * count
                if samples and ((arena.combat is None and len(samples) < upper) or any(d < 0 or d >= 1 << 61 for d in samples)):
                    raise ValueError("expected up to three outbound delay samples per command")
                delay_spans.append(Span(len(delays), len(samples)))
                delays.extend(samples)
            inbound_spans = []
            for samples in arena.inbound_delays:
                if samples and ((arena.combat is None and len(samples) < 3 * len(arena.deadlines))
                                or any(d < 0 or d >= 1 << 61 for d in samples)):
                    raise ValueError("expected up to three inbound delay samples per server tick")
                inbound_spans.append(Span(len(delays), len(samples)))
                delays.extend(samples)
            swing_spans = []
            for samples in arena.swing_delays:
                if any(d < 0 or d >= 1 << 61 for d in samples):
                    raise ValueError("invalid swing delay sample")
                swing_spans.append(Span(len(delays), len(samples)))
                delays.extend(samples)
            plans.append(Plan((Span * 2)(*frame_spans), deadline_span, impulse_span, (Span * 2)(*delay_spans),
                              (Span * 2)(*inbound_spans), (Span * 2)(*swing_spans), platform_span,
                              arena.world.height, arena.world.slipperiness, terrain.void_y if terrain else 0.,
                              (Time * 2)(*arena.outbound), (Time * 2)(*arena.inbound),
                              arena.first_player, _TRACKING_MODES[arena.targeting], arena.combat is not None, terrain is not None, arena.end,
                              NativeCombatRules(*astuple(arena.combat_rules))))
        self.visible = bool(tracked) and all(tracked)
        self.link_random = ((LinkRandom * len(rngs))(*(rng or LinkRandom() for rng in rngs))
                            if any(rng is not None for rng in rngs) else None)
        self.combat_seeds = (CombatSeed * len(states))(*combat_seeds)
        self.tiles = (Tile * len(tiles))(*tiles)
        self.states = (State * len(states))(*states)
        self.plans = (Plan * len(plans))(*plans)
        self.frames = (Frame * len(frames))(*frames)
        self.cmds = (Command * len(cmds))(*cmds)
        self.deadlines = (Time * len(deadlines))(*deadlines)
        self.impulses = (Impulse * len(impulses))(*impulses)
        self.delays = (Time * len(delays))(*delays)


def validate_library(library):
    lib = c.CDLL(str(Path(library).resolve()))
    abi = getattr(lib, "swordbot_wave_abi", None)
    if abi is None or abi() != _WAVE_ABI:
        raise ValueError("rebuild the native event-wave library for this checkout")
    return lib


class EventWave:
    def __init__(self, library, inputs):
        self.lib = lib = validate_library(library)
        lib.swordbot_wave_new.argtypes = [c.POINTER(State), c.POINTER(Plan), c.POINTER(CombatSeed), c.POINTER(LinkRandom), PolicySpec, c.c_size_t, c.POINTER(Tile), c.c_size_t]
        lib.swordbot_wave_new.restype = c.c_void_p
        lib.swordbot_wave_delete.argtypes = [c.c_void_p]
        lib.swordbot_wave_delete.restype = None
        lib.swordbot_wave_advance.argtypes = [c.c_void_p, c.POINTER(Frame), c.POINTER(Command), c.POINTER(Time),
                                             c.POINTER(Impulse), c.POINTER(Time), Int, Int]
        lib.swordbot_wave_advance.restype = c.c_int64
        lib.swordbot_wave_ready.argtypes = [c.c_void_p, c.POINTER(Frame), c.POINTER(Time), c.POINTER(Impulse),
                                           c.POINTER(Time), Int, Int, c.POINTER(c.POINTER(Request)),
                                           c.POINTER(c.POINTER(Spatial)), c.POINTER(c.POINTER(c.c_float)),
                                           c.POINTER(c.POINTER(c.c_uint8))]
        lib.swordbot_wave_ready.restype = c.c_int64
        lib.swordbot_wave_submit.argtypes = [c.c_void_p, c.POINTER(Command), c.POINTER(Time), c.c_size_t, Int]
        lib.swordbot_wave_submit.restype = Int
        lib.swordbot_wave_submit_v2.argtypes = [c.c_void_p, c.POINTER(Int), c.POINTER(Command),
                                               c.POINTER(c.c_uint8), c.POINTER(Time), c.c_size_t, Int]
        lib.swordbot_wave_submit_v2.restype = Int
        lib.swordbot_wave_ppo_rows.argtypes = [c.c_void_p, *([c.POINTER(c.POINTER(c.c_float))] * 2)]
        lib.swordbot_wave_ppo_rows.restype = None
        lib.swordbot_wave_floor_patch.argtypes = [c.c_void_p, Int, c.POINTER(c.c_float), c.c_size_t]
        lib.swordbot_wave_floor_patch.restype = Int
        lib.swordbot_wave_voxels.argtypes = lib.swordbot_wave_floor_patch.argtypes
        lib.swordbot_wave_voxels.restype = Int
        if hasattr(lib, "swordbot_wave_multiscale"):
            lib.swordbot_wave_multiscale.argtypes = [c.c_void_p, c.POINTER(c.c_float), c.c_size_t]
            lib.swordbot_wave_multiscale.restype = Int
        lib.swordbot_wave_end_reasons.argtypes = [c.c_void_p, c.POINTER(Int)]
        lib.swordbot_wave_end_reasons.restype = None
        lib.swordbot_wave_ticks.argtypes = [c.c_void_p, c.POINTER(Int)]
        lib.swordbot_wave_ticks.restype = None
        lib.swordbot_wave_combat_state.argtypes = [c.c_void_p, c.POINTER(Int), c.POINTER(Damage)]
        lib.swordbot_wave_combat_state.restype = None
        lib.swordbot_wave_states.argtypes = [c.c_void_p, c.POINTER(State)]
        lib.swordbot_wave_states.restype = None
        lib.swordbot_wave_trace.argtypes = [c.c_void_p, c.POINTER(c.c_size_t)]
        lib.swordbot_wave_trace.restype = c.POINTER(Trace)
        self.inputs = inputs
        self._policy_count = self._request_count = 0
        self.handle = lib.swordbot_wave_new(inputs.states, inputs.plans, inputs.combat_seeds, inputs.link_random, inputs.policy_spec, len(inputs.states), inputs.tiles, len(inputs.tiles))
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
        if self.inputs.policy is not None:
            raise ValueError("policy shards require ready_policy and submit_policy")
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
            raise RuntimeError("native wave failed (allocation or exhausted packet delay tape)")

    def ready(self, server_limit, *, trace=False):
        """Return borrowed local input rows, valid until submit or close."""
        if self.inputs.policy is not None:
            raise ValueError("policy shards require ready_policy")
        count, requests, *_ = self._ready(server_limit, trace)
        return count, requests

    def ready_visible(self, server_limit, *, trace=False):
        """Return count, request rows and dense v2 spatial rows in the same order."""
        if self.inputs.policy is not None or not self.inputs.visible:
            raise ValueError("visible batches require tracking in every arena")
        return self._ready(server_limit, trace)[:3]

    def _ready(self, server_limit, trace):
        if self.handle is None or not 0 < server_limit < 1 << 31:
            raise ValueError("expected open shard and a positive absolute server limit")
        data = self.inputs
        output = c.POINTER(Request)()
        features = c.POINTER(Spatial)()
        obs, mask = c.POINTER(c.c_float)(), c.POINTER(c.c_uint8)()
        count = self.lib.swordbot_wave_ready(self.handle, data.frames, data.deadlines, data.impulses, data.delays,
                                             server_limit, trace, c.byref(output), c.byref(features), c.byref(obs), c.byref(mask))
        self._check_count(count)
        self._request_count = count
        return count, output, features, obs, mask

    def ready_policy(self, server_limit, *, trace=False):
        """Return count, request metadata, C-contiguous float32 observations and bool attack masks.

        The CPU tensors borrow native storage. Consume or clone before calling
        ready_policy again or closing the wave. Treat the returned tensors as read-only.
        """
        if self.inputs.policy is None:
            raise ValueError("policy batches require a v2 combat spec")
        import torch
        count, requests, _, obs, mask = self._ready(server_limit, trace)
        self._policy_count = count
        width = self.inputs.policy.features
        actions = self.inputs.policy.max_attack_presses + 1
        if not count:
            return count, requests, torch.empty((0, width), dtype=torch.float32), torch.empty((0, actions), dtype=torch.bool)
        rows = torch.frombuffer((c.c_float * (count * width)).from_address(c.addressof(obs.contents)),
                                dtype=torch.float32).view(count, width)
        masks = torch.frombuffer((c.c_uint8 * (count * actions)).from_address(c.addressof(mask.contents)),
                                 dtype=torch.bool).view(count, actions)
        return count, requests, rows, masks

    def ppo_rows(self):
        '''Borrow legacy observation and separate privileged critic rows for the current requests.'''
        import torch
        count = self._policy_count
        if self.handle is None or not count:
            raise RuntimeError("expected pending policy decisions")
        legacy, critic = c.POINTER(c.c_float)(), c.POINTER(c.c_float)()
        self.lib.swordbot_wave_ppo_rows(self.handle, c.byref(legacy), c.byref(critic))
        return tuple(torch.frombuffer((c.c_float * (count * width)).from_address(c.addressof(ptr.contents)),
                                      dtype=torch.float32).view(count, width)
                     for ptr, width in ((legacy, LEGACY_WIDTH), (critic, 3)))

    def ticks(self):
        if self.handle is None:
            raise RuntimeError("shard is closed")
        ticks = (Int * len(self.inputs.states))()
        self.lib.swordbot_wave_ticks(self.handle, ticks)
        return ticks

    def submit_policy(self, choices, *, commands=None, scripted=None, trace=False):
        """Accept one contiguous CPU int32 action row per pending request."""
        import torch
        if self.handle is None or self.inputs.policy is None:
            raise ValueError("expected an open v2 policy shard")
        if (not isinstance(choices, torch.Tensor) or choices.device.type != "cpu" or choices.dtype != torch.int32
                or choices.ndim != 2 or choices.shape[1] != 9 or not choices.is_contiguous()):
            raise ValueError("expected a contiguous CPU int32 tensor with nine columns")
        if (commands is None) != (scripted is None) or (commands is not None and (
                not isinstance(commands, Command * len(choices))
                or not isinstance(scripted, c.c_uint8 * len(choices)))):
            raise ValueError("mixed submissions require matching command and dispatch buffers")
        result = self.lib.swordbot_wave_submit_v2(self.handle, c.cast(choices.data_ptr(), c.POINTER(Int)),
                                                  commands, scripted, self.inputs.delays, len(choices), trace)
        self._check_count(result)
        if not result:
            raise ValueError("submit one legal v2 action per pending request")
        self._policy_count = self._request_count = 0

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
        self._request_count = 0

    def voxels(self, radius):
        """Versioned XYZ local patch for the fully loaded static-map profile."""
        import numpy as np

        rows = np.empty((self._request_count, voxel_width(radius)), dtype=np.float32)
        if not self.lib.swordbot_wave_voxels(self.handle, radius,
                rows.ctypes.data_as(c.POINTER(c.c_float)), len(rows)):
            raise RuntimeError("could not encode terrain voxels")
        return rows

    def multiscale(self):
        import numpy as np
        from physics.terrain_observation import MULTISCALE_WIDTH

        rows = np.empty((self._request_count, MULTISCALE_WIDTH), dtype=np.float32)
        if not self.lib.swordbot_wave_multiscale(self.handle,
                rows.ctypes.data_as(c.POINTER(c.c_float)), len(rows)):
            raise RuntimeError("could not encode multiscale terrain")
        return rows

    def floor_patches(self, radius):
        """Owned contiguous float32 terrain rows at the pending decision boundaries."""
        import torch
        width = patch_width(radius)
        if self.handle is None or not self._request_count:
            raise RuntimeError("expected pending client decisions")
        result = torch.empty((self._request_count, width), dtype=torch.float32)
        if not self.lib.swordbot_wave_floor_patch(self.handle, radius,
                c.cast(result.data_ptr(), c.POINTER(c.c_float)), len(result)):
            raise RuntimeError("could not encode terrain rows")
        return result

    def end_reasons(self):
        if self.handle is None:
            raise RuntimeError("shard is closed")
        output = (Int * len(self.inputs.states))()
        self.lib.swordbot_wave_end_reasons(self.handle, output)
        return tuple(NativeEnd(reason) for reason in output)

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

    def combat_states(self):
        """Return arena outcomes (winner 0/1, timeout -1, running -2, truncation -3, draw -4) and damage."""
        if self.handle is None:
            raise ValueError("shard is closed")
        size = len(self.inputs.states)
        outcomes, damage = (Int * size)(), (Damage * (2 * size))()
        self.lib.swordbot_wave_combat_state(self.handle, outcomes, damage)
        return outcomes, damage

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
