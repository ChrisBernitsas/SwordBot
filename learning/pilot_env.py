"""Observation-only controls and seeded flat-ground matches for the offline pilot."""

from dataclasses import dataclass, replace
from math import atan2, cos, degrees, hypot, radians, sin
from random import Random

from physics.damage import PlayerDamageState, Weapon
from physics.combat_rules import VANILLA
from physics.duel import AttackIntent, Duel, DuelConfig, Observation, PlayerSetup, TargetingYaw
from physics.equipment import Armor, FULL_DIAMOND
from physics.movement import ClientMovement
from physics.scheduler import ArmSwing, DuelScheduler, Stage
from physics.scripted import ScriptedOpponent
from physics.timing import ClientFrameClock, LinkTiming, MS_NS, TICK_NS, TickClock

SCHEMA = 1
FEATURES = 30
HEADS = (3, 4, 3)
MAX_TICKS = 360


@dataclass(frozen=True)
class LoadoutOptions:
    armor: tuple[Armor, ...] = (FULL_DIAMOND,)
    health: tuple[float, float] = (20., 20.)
    weapon: Weapon = Weapon.DIAMOND_SWORD
    weapon_choices: tuple[Weapon, ...] = ()
    sharpness: int = 0
    protection_epf: int = 0

    def __post_init__(self):
        low, high = self.health
        if not self.armor or not all(isinstance(profile, Armor) for profile in self.armor):
            raise ValueError("loadout requires at least one armor profile")
        if not 0 < low <= high <= 20 or not isinstance(self.weapon, Weapon):
            raise ValueError("loadout requires starting health in (0, 20] and a valid weapon")
        if not all(isinstance(weapon, Weapon) for weapon in self.weapon_choices):
            raise ValueError("loadout weapon choices must be known weapons")


class Features:
    """No access to the duel, scheduler, reward, or episode seed."""

    def __init__(self):
        self.previous = None
        self.controls = (0.0,) * 3

    def encode(self, observation: Observation, reference):
        own, remote = observation.own, observation.opponent
        dx, dy, dz = (b - a for a, b in zip(own.movement.position, remote.feet))
        vx, vy, vz = own.movement.velocity
        yaw = radians(own.yaw)
        sine, cosine = sin(yaw), cos(yaw)
        relative = (dx, dy, dz)
        if self.previous is None:
            ddx, ddy, ddz = 0.0, 0.0, 0.0
        else:
            ddx, ddy, ddz = (a - b for a, b in zip(relative, self.previous))
        valid = self.previous is not None
        self.previous = relative
        head = remote.yaw if remote.head_yaw is None else remote.head_yaw
        facing, remote_head = radians(remote.yaw - own.yaw), radians(head - own.yaw)
        lateral, ahead = dx * cosine + dz * sine, dz * cosine - dx * sine
        aim = radians(reference.yaw - own.yaw)
        bearing_after_turn = atan2(-lateral, ahead) - aim
        values = (
            lateral / 4, dy / 2, ahead / 4, hypot(dx, dz) / 4,
            vx * cosine + vz * sine, vy, vz * cosine - vx * sine,
            ddx * cosine + ddz * sine, ddy, ddz * cosine - ddx * sine, valid,
            own.health / 20, own.hurt_time / 10, own.movement.on_ground, own.movement.sprinting,
            own.pitch / 90, sin(facing), cos(facing), sin(remote_head), cos(remote_head),
            remote.pitch / 90, remote.hurt_time / 10, remote.on_ground, remote.sprinting,
            reference.attack_presses, sin(bearing_after_turn), cos(bearing_after_turn), *self.controls,
        )
        return tuple(max(-2.0, min(2.0, float(value))) for value in values)

    def record(self, action):
        move = action.movement
        self.controls = (float(move.forward) - move.back, float(move.jump), float(action.attack_presses))


def tactics(observation, reference, choices):
    """Default choices exactly retain Medium. All choices emit a complete tap or none."""
    attack, travel, jump = choices
    press = (reference.attack_presses, 1, 0)[attack]
    forward = (reference.movement.forward, True, False, False)[travel]
    jumping = (reference.movement.jump,
               observation.own.movement.on_ground and observation.own.hurt_time >= 8, True)[jump]
    return replace(reference, attack_presses=press, attack_held=False,
                   movement=replace(reference.movement, forward=forward, back=travel == 3, jump=jumping))


@dataclass(frozen=True)
class Match:
    ticks: int
    score: float
    timeout: bool
    dealt: float
    received: float
    taps: int
    swings: int
    requests: int
    admitted: int
    hits: int
    first_hit: int
    rtt_ms: tuple[float, float]


def scenario(seed, flipped, max_rtt_ms, targeting, *, half_separation=(1.6, 2.4), yaw_offset=15,
             approach_motion=((0., 0.), (0., 0.)), yaw_bias=(0., 0.), max_ticks=MAX_TICKS,
             loadouts=(LoadoutOptions(), LoadoutOptions()), role_rtt_caps=None, role_rtt_ranges=None,
             equipment_override=None, client_feedback=False, terrain=None, terrain_spawns=None, administrative_limit=False, combat_rules=VANILLA):
    seeds = Random(seed)
    geometry, transport, clocks = (Random(seeds.getrandbits(64)) for _ in range(3))
    aim_seeds = tuple(seeds.getrandbits(48) for _ in range(2))
    timing_seed = seeds.getrandbits(64)
    angle = geometry.uniform(-3.141592653589793, 3.141592653589793)
    stride = geometry.uniform(*half_separation)
    x, z = stride * cos(angle), stride * sin(angle)
    yaw = degrees(atan2(-x, z))
    if len(loadouts) != 2 or any(not isinstance(loadout, LoadoutOptions) for loadout in loadouts):
        raise ValueError("expected loadout options for each player")
    equipment = []
    for loadout in loadouts:
        rng = Random(seeds.getrandbits(64))
        armor, health = rng.choice(loadout.armor), rng.uniform(*loadout.health)
        weapon = rng.choice(loadout.weapon_choices) if loadout.weapon_choices else loadout.weapon
        equipment.append((armor, health, weapon))
    if equipment_override is not None:
        equipment = [(armor, original[1], weapon)
                     for original, (armor, weapon) in zip(equipment, equipment_override, strict=True)]
    if terrain_spawns is not None:
        if terrain is None or len(terrain_spawns) != 2 or any(len(feet) != 3 for feet in terrain_spawns):
            raise ValueError("expected two terrain spawn coordinates")
        ax, _, az = terrain_spawns[0]
        bx, _, bz = terrain_spawns[1]
        yaw = degrees(atan2(ax-bx, bz-az))
    # Positive radial motion is toward the other spawn. Positive lateral
    # motion is to the left of that bearing, regardless of initial facing.
    velocity = []
    u, v = cos(angle), sin(angle)
    if terrain_spawns is not None:
        separation = hypot(bx-ax, bz-az)
        if separation <= 0 and any(radial or lateral for radial,lateral in approach_motion):
            raise ValueError("terrain approach motion requires distinct horizontal spawns")
        if separation:
            u, v = (bx-ax)/separation, (bz-az)/separation
    for sign, (radial, lateral) in zip((1, -1), approach_motion, strict=True):
        vx, vz = sign * (radial * u + lateral * v), sign * (radial * v - lateral * u)
        velocity.append((vx or 0., -.0784, vz or 0.))
    height = terrain.height if terrain is not None else 4
    feet = terrain_spawns if terrain_spawns is not None else ((-x, height, -z), (x, height, z))
    grounded = tuple(terrain is None or terrain.move(pos, (0., -.01, 0.)).clipped_y for pos in feet)
    setups = tuple(
        PlayerSetup(ClientMovement(feet[i], velocity[i], grounded[i]),
                    PlayerDamageState(health=health, protection_epf=loadouts[i].protection_epf), weapon,
                    yaw + i * 180 + geometry.uniform(-yaw_offset, yaw_offset) + yaw_bias[i], armor=armor,
                    sharpness=loadouts[i].sharpness)
        for i, (armor, health, weapon) in enumerate(equipment)
    )
    links = []
    caps = (max_rtt_ms, max_rtt_ms) if role_rtt_caps is None else role_rtt_caps
    if len(caps) != 2 or any(type(cap) is not int or cap < 0 for cap in caps):
        raise ValueError("expected two nonnegative role RTT caps in milliseconds")
    ranges = tuple((0, cap) for cap in caps) if role_rtt_ranges is None else role_rtt_ranges
    if (len(ranges) != 2 or role_rtt_caps is not None and role_rtt_ranges is not None
            or any(type(low) is not int or type(high) is not int or not 0 <= low <= high for low, high in ranges)):
        raise ValueError("expected two ordered nonnegative role RTT ranges in milliseconds")
    for low, high in ranges:
        rtt = transport.randrange(low * MS_NS, high * MS_NS + 1)
        outgoing = int(rtt * transport.uniform(.3, .7))
        incoming = rtt - outgoing
        links.append(LinkTiming(outgoing, incoming, min(3 * MS_NS, outgoing), min(3 * MS_NS, incoming)))
    frames = tuple(ClientFrameClock(TickClock(clocks.randrange(TICK_NS), 16 * MS_NS, jitter_ns=2 * MS_NS))
                   for _ in range(2))
    order = (1, 0) if flipped else (0, 1)
    duel = Duel(*(setups[i] for i in order), seed=seed,
                config=DuelConfig(max_ticks=max_ticks, targeting_yaw=targeting, terrain=terrain,
                                  administrative_limit=administrative_limit, combat_rules=combat_rules))
    scheduler = DuelScheduler(duel, client_clocks=tuple(frames[i] for i in order),
                              links=tuple(links[i] for i in order), timing_seed=timing_seed, client_order=order,
                              client_feedback=client_feedback)
    return scheduler, aim_seeds, tuple(link.rtt_ns / MS_NS for link in links)


def play(seed, flipped, opponent_level, learner_factory, *, max_rtt_ms=75, targeting=TargetingYaw.BODY,
         on_reward=None, shaping=0.0, check_budget=lambda: None, reward_components=None,
         opponent_factory=None, scenario_options=None):
    scheduler, aim_seeds, rtt_ms = scenario(seed, flipped, max_rtt_ms, targeting, **(scenario_options or {}))
    learner = int(flipped)
    starting_own, starting_rival = (scheduler.duel.server[i].damage.health for i in (learner, 1 - learner))
    controller = learner_factory(aim_seeds[0])
    opponent = (ScriptedOpponent(opponent_level, seed=aim_seeds[1]) if opponent_factory is None
                else opponent_factory(aim_seeds[1]))
    taps = swings = requests = admitted = hits = first_hit = 0
    previous_dealt = previous_received = 0.0

    def act(player, _, observation):
        nonlocal taps
        if player != learner:
            return opponent.act(observation)
        action = controller.act(observation)
        if (action.attack_presses not in (0, 1) or action.attack_held or action.block or action.weapon is not None
                or action.right_click is not None or action.movement.sneak):
            raise ValueError("expected a scoped single-tap pilot action")
        taps += action.attack_presses
        return action

    while True:
        check_budget()
        frame = scheduler.step_observed(act)
        for event in frame.packets:
            if event.stage is Stage.GENERATED and event.packet.player == learner and event.packet.to_server:
                swings += isinstance(event.packet.payload, ArmSwing)
                requests += isinstance(event.packet.payload, AttackIntent)
        for event in frame.server.attacks:
            is_learner = event.intent.attacker == learner
            if event.damage.accepted and first_hit == 0:
                first_hit = 1 if is_learner else -1
            if is_learner:
                admitted += event.admitted
                hits += event.damage.accepted

        own, rival = (scheduler.duel.server[i].damage.health for i in (learner, 1 - learner))
        dealt, received = starting_rival - rival, starting_own - own
        outcome = frame.server.outcome
        score = .5 if not outcome or outcome.winner is None else float(outcome.winner == learner)
        if on_reward is not None:
            terminal = 0.0 if not outcome else (-.1 if outcome.winner is None else 2 * score - 1)
            positive = shaping * (dealt - previous_dealt) / 20
            negative = -shaping * (received - previous_received) / 20
            if reward_components is not None:
                reward_components(terminal, positive, negative)
            on_reward(terminal + shaping * ((dealt - previous_dealt) - (received - previous_received)) / 20)
        if outcome:
            return Match(frame.server.tick, score, outcome.winner is None, dealt, received,
                         taps, swings, requests, admitted, hits, first_hit, rtt_ms)
        previous_dealt, previous_received = dealt, received
