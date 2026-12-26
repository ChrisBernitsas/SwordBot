"""Deterministic two-player Survival duel with immediate delivery at phase boundaries."""

import math
import random
from dataclasses import dataclass, replace
from enum import Enum
from typing import Optional, Tuple

from physics._math import Vec3, float32
from physics.attack import ServerPlayer, admits_player_attack, step_attack_input
from physics.collision import CollisionBody, resolve_player_push
from physics.damage import (
    MeleeAttacker, MeleeResult, PlayerDamageState, Weapon, resolve_melee_attempt,
    tick_hurt_animation, tick_hurt_resistance,
)
from physics.geometry import player_bounds
from physics.knockback import WireVelocity, add_sprint_knockback, encode_velocity_packet, melee_knockback
from physics.movement import ClientMovement, FlatGround, MovementInput, apply_velocity_packet, step_movement
from physics.targeting import ClientTarget, ClientView, pick_player


@dataclass(frozen=True)
class DuelAction:
    movement: MovementInput = MovementInput()
    yaw: Optional[float] = None
    pitch: Optional[float] = None
    attack_presses: int = 0
    attack_held: bool = False
    block: bool = False
    weapon: Optional[Weapon] = None


@dataclass(frozen=True)
class PlayerSetup:
    movement: ClientMovement
    damage: PlayerDamageState = PlayerDamageState()
    weapon: Weapon = Weapon.EMPTY_HAND
    yaw: float = 0.0
    pitch: float = 0.0
    fall_distance: float = 0.0
    server_velocity: Optional[Vec3] = None


@dataclass(frozen=True)
class ClientState:
    movement: ClientMovement
    health: float
    weapon: Weapon
    yaw: float
    pitch: float
    blocking: bool = False
    hurt_time: int = 0
    miss_counter: int = 0
    reported_sprinting: bool = False


@dataclass(frozen=True)
class ServerState:
    feet: Vec3
    velocity: Vec3
    on_ground: bool
    yaw: float
    pitch: float
    sprinting: bool
    fall_distance: float
    weapon: Weapon
    damage: PlayerDamageState


@dataclass(frozen=True)
class OpponentView:
    feet: Vec3
    yaw: float
    pitch: float
    on_ground: bool
    sprinting: bool
    weapon: Weapon
    blocking: bool
    hurt_time: int


@dataclass(frozen=True)
class Observation:
    own: ClientState
    opponent: OpponentView


@dataclass(frozen=True)
class AttackIntent:
    attacker: int
    target: int


@dataclass(frozen=True)
class VelocityUpdate:
    target: int
    wire: WireVelocity


@dataclass(frozen=True)
class AttackEvent:
    intent: AttackIntent
    admitted: bool
    damage: MeleeResult
    velocity: Optional[VelocityUpdate]


@dataclass(frozen=True)
class MovementReport:
    player: int
    feet: Vec3
    on_ground: bool
    yaw: float
    pitch: float
    sprint_change: Optional[bool]


class EndReason(Enum):
    DEATH = "death"
    TIMEOUT = "timeout"


@dataclass(frozen=True)
class Outcome:
    reason: EndReason
    winner: Optional[int]


@dataclass(frozen=True)
class TickResult:
    tick: int
    attacks: Tuple[AttackEvent, ...]
    reports: Tuple[MovementReport, ...]
    outcome: Optional[Outcome]


@dataclass(frozen=True)
class DuelConfig:
    floor_height: int = 4
    slipperiness: float = 0.6
    max_ticks: int = 1200


class Duel:
    """Step IDs 0 and 1 in fixed order. Recreate with the same setup and seed to replay."""

    def __init__(
        self,
        first: PlayerSetup,
        second: PlayerSetup,
        *,
        seed: int = 0,
        config: DuelConfig = DuelConfig(),
    ):
        if (not isinstance(config.max_ticks, int) or config.max_ticks <= 0
                or not isinstance(config.floor_height, int)
                or not 0 < config.slipperiness <= 1):
            raise ValueError("expected a positive tick budget, integer floor and slipperiness in (0, 1]")
        setups = first, second
        for setup in setups:
            if (not 0 < setup.damage.health <= setup.damage.max_health or
                    setup.movement.position[1] < config.floor_height or
                    not 0 <= setup.damage.armor_points <= 20):
                raise ValueError("initial players must be alive, above the floor and have valid armor")
            if setup.damage.blocking and setup.weapon is Weapon.EMPTY_HAND:
                raise ValueError("initial blocking requires a sword")
        self._config = config
        self._world = FlatGround(config.floor_height, config.slipperiness)
        self._rng = random.Random(seed)
        self._tick = 0
        self._outcome: Optional[Outcome] = None
        self._clients = [
            ClientState(p.movement, p.damage.health, p.weapon, p.yaw, p.pitch,
                        p.damage.blocking, p.damage.hurt_time, reported_sprinting=p.movement.sprinting)
            for p in setups
        ]
        self._server = [
            ServerState(p.movement.position,
                        p.movement.velocity if p.server_velocity is None else p.server_velocity,
                        p.movement.on_ground, p.yaw, p.pitch, p.movement.sprinting,
                        p.fall_distance, p.weapon, p.damage)
            for p in setups
        ]

    @property
    def clients(self) -> Tuple[ClientState, ClientState]:
        return self._clients[0], self._clients[1]

    @property
    def server(self) -> Tuple[ServerState, ServerState]:
        return self._server[0], self._server[1]

    @property
    def outcome(self) -> Optional[Outcome]:
        return self._outcome

    def observe(self, player: int) -> Observation:
        """Read client-visible state. Exact resistance and server motion are diagnostic state."""
        if player not in (0, 1):
            raise ValueError("player ID must be 0 or 1")
        opponent = 1 - player
        other = self._server[opponent]
        return Observation(self._clients[player], OpponentView(
            other.feet, other.yaw, other.pitch, other.on_ground, other.sprinting,
            other.weapon, other.damage.blocking, self._clients[opponent].hurt_time,
        ))

    def step(self, first: DuelAction = DuelAction(), second: DuelAction = DuelAction()) -> TickResult:
        if self._outcome is not None:
            raise RuntimeError("duel has ended")
        actions = first, second
        for action in actions:
            if not isinstance(action.attack_presses, int) or action.attack_presses < 0:
                raise ValueError("attack presses must be a nonnegative integer")
            if action.weapon is not None and not isinstance(action.weapon, Weapon):
                raise ValueError("weapon must be a supported Weapon")
            if action.yaw is not None and not math.isfinite(action.yaw):
                raise ValueError("yaw must be finite")
            if action.pitch is not None and not -90 <= action.pitch <= 90:
                raise ValueError("pitch must be in [-90, 90]")

        intents = []
        for player, action in enumerate(actions):
            intents.extend(self._prepare_input(player, action))

        attacks = tuple(self._resolve_attack(intent) for intent in intents)
        for event in attacks:
            self._deliver_attack(event)

        reports = tuple(self._move_client(player, action) for player, action in enumerate(actions)
                        if not self._server[player].damage.dead)
        for report in reports:
            self._accept_movement(report)

        self._tick += 1
        for player, state in enumerate(self._server):
            if state.damage.dead:
                self._outcome = Outcome(EndReason.DEATH, 1 - player)
                break
        if self._outcome is None and self._tick >= self._config.max_ticks:
            self._outcome = Outcome(EndReason.TIMEOUT, None)
        return TickResult(self._tick, attacks, reports, self._outcome)

    def _prepare_input(self, player: int, action: DuelAction) -> Tuple[AttackIntent, ...]:
        client = self._clients[player]
        server = self._server[player]
        opponent = self.observe(player).opponent
        yaw = client.yaw if action.yaw is None else action.yaw
        pitch = client.pitch if action.pitch is None else action.pitch
        weapon = client.weapon if action.weapon is None else action.weapon
        blocking = action.block and weapon is not Weapon.EMPTY_HAND
        pick = pick_player(
            ClientView(client.movement.position, yaw, pitch),
            ClientTarget(1 - player, player_bounds(opponent.feet)),
            floor_height=self._config.floor_height,
        )
        click = step_attack_input(
            client.miss_counter, pick, queued_presses=action.attack_presses, held=action.attack_held,
            using_item=client.blocking and weapon is client.weapon,
        )
        # The model publishes both equipment/use changes before processing attacks.
        self._clients[player] = replace(client, yaw=yaw, pitch=pitch, weapon=weapon, blocking=blocking,
                                        hurt_time=max(0, client.hurt_time - 1), miss_counter=click.miss_counter)
        damage = replace(tick_hurt_resistance(server.damage), blocking=blocking)
        self._server[player] = replace(server, weapon=weapon, damage=damage)
        return tuple(AttackIntent(player, target) for target in click.attempts)

    def _resolve_attack(self, intent: AttackIntent) -> AttackEvent:
        source = self._server[intent.attacker]
        target = self._server[intent.target]
        admitted = not source.damage.dead and admits_player_attack(
            intent.target, ServerPlayer(intent.attacker, source.feet),
            ServerPlayer(intent.target, target.feet), visible=True,
        )
        hit = resolve_melee_attempt(
            MeleeAttacker(weapon=source.weapon, sprinting=source.sprinting, fall_distance=source.fall_distance,
                          on_ground=source.on_ground),
            target.damage, valid_target=admitted,
        )
        self._server[intent.target] = replace(target, damage=hit.target)
        velocity = None
        if hit.sends_velocity:
            if hit.base_knockback:
                motion = melee_knockback(source.feet, target.feet, target.velocity, attacker_yaw=source.yaw,
                                         sprinting=hit.sprint_bonus, overlap_direction=self._overlap_direction)
            else:
                motion = add_sprint_knockback(target.velocity, source.yaw)
            velocity = VelocityUpdate(intent.target, encode_velocity_packet(motion))
        if hit.sprint_bonus:
            x, y, z = source.velocity
            self._server[intent.attacker] = replace(source, velocity=(x * 0.6, y, z * 0.6), sprinting=False)
        return AttackEvent(intent, admitted, hit, velocity)

    def _overlap_direction(self) -> Tuple[float, float]:
        angle = self._rng.random() * math.tau
        return math.cos(angle), math.sin(angle)

    def _deliver_attack(self, event: AttackEvent) -> None:
        if not event.damage.accepted:
            return
        target = event.intent.target
        client = self._clients[target]
        movement = client.movement
        if event.velocity is not None:
            movement = apply_velocity_packet(movement, event.velocity.wire)
        self._clients[target] = replace(
            client, movement=movement, health=event.damage.target.health,
            hurt_time=event.damage.target.hurt_time if event.damage.base_knockback else client.hurt_time,
        )

    def _move_client(self, player: int, action: DuelAction) -> MovementReport:
        state = self._clients[player]
        movement = step_movement(state.movement, action.movement, self._world,
                                 yaw=state.yaw, using_item=state.blocking)
        sprint = movement.sprinting
        sprint_change = sprint if sprint != state.reported_sprinting else None
        self._clients[player] = replace(state, movement=movement, reported_sprinting=sprint)
        return MovementReport(player, movement.position, movement.on_ground, state.yaw, state.pitch, sprint_change)

    def _accept_movement(self, report: MovementReport) -> None:
        player = report.player
        state = self._server[player]
        neighbor = self._server[1 - player]
        self._server[player], self._server[1 - player] = apply_server_movement(
            state, neighbor, report, self._world,
        )


def apply_server_movement(
    state: ServerState, neighbor: ServerState, report: MovementReport, world: FlatGround,
) -> Tuple[ServerState, ServerState]:
    """Apply the duel's shadow movement and post-report push to both server states."""
    sprint = state.sprinting if report.sprint_change is None else report.sprint_change
    dy = report.feet[1] - state.feet[1]
    # Server motion is a shadow update from old server state and packet facts.
    jumped = state.on_ground and not report.on_ground and dy > 0.0
    shadow = step_movement(
        ClientMovement(state.feet, state.velocity, state.on_ground, sprint_ticks=int(state.sprinting)),
        MovementInput(jump=jumped), world, yaw=report.yaw, sprint_override=sprint,
    )
    fall_distance = 0.0 if report.on_ground else state.fall_distance
    if not report.on_ground and dy < 0.0:
        fall_distance = float32(fall_distance + float32(-dy))
    state = replace(
        state, feet=report.feet, on_ground=report.on_ground, velocity=shadow.velocity,
        yaw=report.yaw, pitch=report.pitch, sprinting=sprint, fall_distance=fall_distance,
        damage=tick_hurt_animation(state.damage),
    )
    velocity, other_velocity = resolve_player_push(
        CollisionBody(state.feet, state.velocity),
        CollisionBody(neighbor.feet, neighbor.velocity, pushable=not neighbor.damage.dead),
        server_side=True,
    )
    return replace(state, velocity=velocity), replace(neighbor, velocity=other_velocity)
