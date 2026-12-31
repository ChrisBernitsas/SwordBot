"""Deterministic two-player Survival duel with immediate delivery at phase boundaries."""

import math
import random
from dataclasses import dataclass, replace
from enum import Enum
from typing import Optional, Tuple, Union

from physics._math import Vec3, float32
from physics.attack import AttackTick, ServerPlayer, admits_player_attack, step_attack_input
from physics.collision import CollisionBody, resolve_player_push
from physics.damage import (
    HitKind, MeleeAttacker, MeleeResult, PlayerDamageState, ProtectionRandom, Weapon,
    attack_damage, resolve_fall_landing, resolve_melee_attempt, tick_hurt_animation, tick_hurt_resistance,
)
from physics.equipment import Armor
from physics.geometry import player_bounds
from physics.item_use import RightClick, step_item_use
from physics.combat_rules import CombatRules, VANILLA
from physics.knockback import WireVelocity, add_sprint_knockback, encode_velocity_packet, melee_knockback
from physics.movement import ClientMovement, FlatGround, MovementInput, apply_velocity_packet, jump_motion, step_movement
from physics.targeting import ClientTarget, ClientView, PickKind, pick_player, trace_blocks
from physics.terrain import Terrain


@dataclass(frozen=True)
class DuelAction:
    movement: MovementInput = MovementInput()
    yaw: Optional[float] = None
    pitch: Optional[float] = None
    attack_presses: int = 0
    attack_held: bool = False
    block: bool = False
    weapon: Optional[Weapon] = None
    use_released: Optional[bool] = None
    right_click: Optional[RightClick] = None


@dataclass(frozen=True)
class PreparedInput:
    attack: AttackTick
    use_starts: int
    use_released: bool


@dataclass(frozen=True)
class ClientInput:
    player: int
    action: DuelAction


@dataclass(frozen=True)
class ClientTravel:
    player: int
    movement: MovementInput = MovementInput()


ClientEvent = Union[ClientInput, ClientTravel]


@dataclass(frozen=True)
class PlayerSetup:
    movement: ClientMovement
    damage: PlayerDamageState = PlayerDamageState()
    weapon: Weapon = Weapon.EMPTY_HAND
    yaw: float = 0.0
    pitch: float = 0.0
    fall_distance: float = 0.0
    server_velocity: Optional[Vec3] = None
    armor: Optional[Armor] = None
    sharpness: int = 0

    def __post_init__(self):
        if type(self.sharpness) is not int or not 0 <= self.sharpness <= 5 or (
            self.sharpness and self.weapon is Weapon.EMPTY_HAND
        ):
            raise ValueError("sharpness requires a starting sword and level 0–5")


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
    head_yaw: Optional[float] = None
    armor: Optional[Armor] = None
    reported_sneaking: bool = False
    right_click_delay: int = 0
    use_stack_replaced: bool = False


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
    attack_attribute: float
    head_yaw: Optional[float] = None
    airborne_dirty: bool = False
    active_use_weapon: Optional[Weapon] = None
    visible_weapon: Optional[Weapon] = None
    armor: Optional[Armor] = None
    sneaking: bool = False
    enchanted_weapon: Weapon = Weapon.EMPTY_HAND
    sharpness: int = 0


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
    head_yaw: Optional[float] = None
    armor: Optional[Armor] = None
    sneaking: bool = False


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
    sneak_change: Optional[bool] = None


class EndReason(Enum):
    DEATH = "death"
    TIMEOUT = "timeout"
    VOID = "void"
    TRUNCATED = "truncated"


@dataclass(frozen=True)
class Outcome:
    reason: EndReason
    winner: Optional[int]

    @property
    def truncated(self) -> bool:
        return self.reason is EndReason.TRUNCATED


@dataclass(frozen=True)
class TickResult:
    tick: int
    attacks: Tuple[AttackEvent, ...]
    reports: Tuple[MovementReport, ...]
    outcome: Optional[Outcome]
    events: Tuple[Union[AttackEvent, MovementReport], ...]


class TargetingYaw(str, Enum):
    HEAD = "head"
    BODY = "body"


@dataclass(frozen=True)
class DuelConfig:
    floor_height: int = 4
    slipperiness: float = 0.6
    max_ticks: Optional[int] = 1200
    targeting_yaw: TargetingYaw = TargetingYaw.HEAD
    terrain: Optional[Terrain] = None
    administrative_limit: bool = False
    combat_rules: CombatRules = VANILLA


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
        if ((config.max_ticks is not None and (type(config.max_ticks) is not int or config.max_ticks <= 0))
                or not isinstance(config.floor_height, int)
                or (config.terrain is not None and not isinstance(config.terrain, Terrain))
                or not 0 < config.slipperiness <= 1):
            raise ValueError("expected a positive tick budget or None, valid floor, and slipperiness in (0, 1]")
        if not isinstance(config.combat_rules, CombatRules):
            raise ValueError("combat_rules must be a CombatRules instance")
        if config.targeting_yaw not in (TargetingYaw.HEAD, TargetingYaw.BODY):
            raise ValueError("targeting_yaw must be head or body")
        setups = first, second
        for setup in setups:
            if (not 0 < setup.damage.health <= setup.damage.max_health or
                    (not config.terrain.admits_spawn(setup.movement.position) if config.terrain is not None
                     else setup.movement.position[1] < config.floor_height) or
                    not 0 <= setup.damage.armor_points <= 20):
                raise ValueError("initial players must be alive, above the floor and have valid armor")
            if setup.damage.blocking and setup.weapon is Weapon.EMPTY_HAND:
                raise ValueError("initial blocking requires a sword")
        setups = tuple(replace(p, damage=replace(p.damage, armor_points=p.armor.points))
                       if p.armor is not None else p for p in setups)
        self._config = config
        self._world = config.terrain if config.terrain is not None else FlatGround(config.floor_height, config.slipperiness)
        self._voided: set[int] = set()
        self._fall_velocity_pending: set[int] = set()
        self._rng = random.Random(seed)
        self._protection_rng = ProtectionRandom(seed)
        self._tick = 0
        self._outcome: Optional[Outcome] = None
        self._clients = [
            ClientState(p.movement, p.damage.health, p.weapon, p.yaw, p.pitch,
                        p.damage.blocking, p.damage.hurt_time, reported_sprinting=p.movement.sprinting,
                        head_yaw=p.yaw, armor=p.armor, reported_sneaking=p.movement.sneaking)
            for p in setups
        ]
        self._server = [
            ServerState(p.movement.position,
                        p.movement.velocity if p.server_velocity is None else p.server_velocity,
                        p.movement.on_ground, p.yaw, p.pitch, p.movement.sprinting,
                        p.fall_distance, p.weapon, p.damage, attack_damage(p.weapon), head_yaw=p.yaw,
                        active_use_weapon=p.weapon if p.damage.blocking else None, visible_weapon=p.weapon,
                        armor=p.armor, sneaking=p.movement.sneaking,
                        enchanted_weapon=p.weapon, sharpness=p.sharpness)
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
            armor=other.armor, sneaking=other.sneaking,
        ))

    def step(self, first: DuelAction = DuelAction(), second: DuelAction = DuelAction()) -> TickResult:
        return self.step_events((
            ClientInput(0, first), ClientTravel(0, first.movement),
            ClientInput(1, second), ClientTravel(1, second.movement),
        ))

    def step_events(self, events: Tuple[ClientEvent, ...]) -> TickResult:
        """Run caller-ordered client phases in one server tick.

        Each travel generates a report from simulated motion. The caller may
        schedule zero or multiple reports per player without supplying recorded state.
        """
        if self._outcome is not None:
            raise RuntimeError("duel has ended")
        for event in events:
            if not isinstance(event, (ClientInput, ClientTravel)) or event.player not in (0, 1):
                raise ValueError("expected a client input or travel event for player 0 or 1")
            if isinstance(event, ClientInput):
                validate_action(event.action)

        ordered = []
        for event in events:
            player = event.player
            if isinstance(event, ClientInput):
                previous = self._clients[player]
                explicit = event.action.right_click is not None
                prepared = self._prepare_input(player, event.action, self.observe(player).opponent,
                                               mapped_client=explicit)
                click = prepared.attack
                current = self._clients[player]
                self._select_weapon(player, current.weapon if (click.attempts or prepared.use_starts
                                                                 or prepared.use_released) else previous.weapon)
                if not explicit or prepared.use_released:
                    self._set_server_block(player, current.blocking)
                for target in click.attempts:
                    if explicit:
                        self._predict_client_attack(player)
                    hit = self._resolve_attack(AttackIntent(player, target))
                    ordered.append(hit)
                    self._deliver_attack(hit)
                if explicit and prepared.use_starts:
                    self._set_server_block(player, True, mapped_client=True)
            elif not self._server[player].damage.dead:
                report = self._move_client(player, event.movement)
                ordered.append(report)
                self._accept_movement(report)

        for player in sorted(self._fall_velocity_pending):
            self._apply_client_velocity(VelocityUpdate(player, encode_velocity_packet(self._server[player].velocity)))
        self._fall_velocity_pending.clear()
        return self._finish_tick(ordered)

    def _finish_tick(self, ordered) -> TickResult:
        # Dedicated-server queued packet handlers precede the player tick.
        self._server = [replace(state, damage=tick_hurt_resistance(state.damage)) for state in self._server]
        self._tick += 1
        dead = [p for p, state in enumerate(self._server) if state.damage.dead]
        if dead:
            reason = EndReason.VOID if self._voided else EndReason.DEATH
            winner = None if self._config.terrain is not None and len(dead) == 2 else 1 - dead[0]
            self._outcome = Outcome(reason, winner)
        elif self._config.max_ticks is not None and self._tick >= self._config.max_ticks:
            reason = EndReason.TRUNCATED if self._config.administrative_limit else EndReason.TIMEOUT
            self._outcome = Outcome(reason, None)
        return TickResult(
            self._tick, tuple(e for e in ordered if isinstance(e, AttackEvent)),
            tuple(e for e in ordered if isinstance(e, MovementReport)), self._outcome, tuple(ordered),
        )

    def _prepare_input(
        self, player: int, action: DuelAction, opponent: OpponentView, *, mapped_client: bool = False,
    ) -> PreparedInput:
        client = self._clients[player]
        yaw = client.yaw if action.yaw is None else action.yaw
        pitch = client.pitch if action.pitch is None else action.pitch
        weapon = client.weapon if action.weapon is None else action.weapon
        continuing_use = client.blocking and weapon is client.weapon and not client.use_stack_replaced
        delay = client.right_click_delay - 1 if client.right_click_delay else 0
        active_at_dispatch = client.blocking if mapped_client or action.right_click is not None else continuing_use
        if action.right_click is not None:
            use = step_item_use(action.right_click, client.right_click_delay, active=client.blocking,
                                same_slot=continuing_use, sword=weapon is not Weapon.EMPTY_HAND)
            blocking, delay, starts, released = use.blocking, use.delay, use.starts, use.released
        else:
            released = not action.block if action.use_released is None else action.use_released
            blocking = weapon is not Weapon.EMPTY_HAND and (
                not released if continuing_use else action.block
            )
            if mapped_client and client.blocking:
                # The use-input branch drains clicks even when polling changed the slot.
                blocking = continuing_use and not released
            starts = int(blocking and not client.blocking)
            released = client.blocking and (released if mapped_client else not blocking)
        pick_yaw = yaw
        if mapped_client and self._config.targeting_yaw == TargetingYaw.HEAD and client.head_yaw is not None:
            pick_yaw = client.head_yaw
        pick = pick_player(
            ClientView(client.movement.position, pick_yaw, pitch, client.movement.eye_height),
            ClientTarget(1 - player, player_bounds(opponent.feet)),
            floor_height=self._config.floor_height,
            solid_cell=self._world.solid_cell if isinstance(self._world, Terrain) else None,
        )
        click = step_attack_input(
            client.miss_counter, pick, queued_presses=action.attack_presses, held=action.attack_held,
            using_item=active_at_dispatch,
        )
        self._clients[player] = replace(client, yaw=yaw, pitch=pitch, weapon=weapon, blocking=blocking,
                                        hurt_time=max(0, client.hurt_time - 1), miss_counter=click.miss_counter,
                                        right_click_delay=delay, use_stack_replaced=False)
        return PreparedInput(click, starts, released)

    def _predict_client_attack(self, player: int) -> None:
        # EntityOtherPlayerMP.attackEntityFrom returns true regardless of server admission.
        state = self._clients[player]
        move = state.movement
        if move.sprinting:
            x, y, z = move.velocity
            self._clients[player] = replace(
                state, movement=replace(move, velocity=(x * .6, y, z * .6), sprint_ticks=0,
                                        sprint_flag=None, sprint_speed=None,
                                        air_sprinting=move.air_sprinting if move.air_sprinting is not None else True),
            )

    def _resolve_attack(self, intent: AttackIntent) -> AttackEvent:
        source = self._server[intent.attacker]
        target = self._server[intent.target]
        visible = True
        if self._config.terrain is not None:
            def eyes(p: ServerState) -> Vec3:
                height = ClientMovement(p.feet, (0., 0., 0.), p.on_ground, sneaking=p.sneaking).eye_height
                return (p.feet[0], p.feet[1] + height, p.feet[2])
            visible = trace_blocks(eyes(source), eyes(target), solid_cell=self._world.solid_cell).kind is not PickKind.BLOCK
        admitted = not source.damage.dead and admits_player_attack(
            intent.target, ServerPlayer(intent.attacker, source.feet),
            ServerPlayer(intent.target, target.feet), visible=visible,
        )
        hit = resolve_melee_attempt(
            MeleeAttacker(weapon=source.weapon, sprinting=source.sprinting, fall_distance=source.fall_distance,
                          on_ground=source.on_ground, attack_attribute=source.attack_attribute,
                          sharpness=source.sharpness if source.weapon is source.enchanted_weapon else 0),
            target.damage, valid_target=admitted, rules=self._config.combat_rules,
            protection_draw=self._protection_rng.below,
        )
        self._server[intent.target] = replace(target, damage=hit.target, airborne_dirty=target.airborne_dirty or hit.applies_knockback)
        velocity = None
        if hit.applies_knockback or (hit.accepted and intent.target in self._fall_velocity_pending):
            if hit.base_knockback:
                motion = melee_knockback(source.feet, target.feet, target.velocity, attacker_yaw=source.yaw,
                                         sprinting=hit.sprint_bonus, overlap_direction=self._overlap_direction,
                                         rules=self._config.combat_rules)
            elif hit.sprint_bonus:
                motion = add_sprint_knockback(target.velocity, source.yaw, rules=self._config.combat_rules)
            else:
                motion = target.velocity
            if hit.sends_velocity or intent.target in self._fall_velocity_pending:
                self._fall_velocity_pending.discard(intent.target)
                velocity = VelocityUpdate(intent.target, encode_velocity_packet(motion))
            else:
                self._server[intent.target] = replace(self._server[intent.target], velocity=motion)
        if hit.sprint_bonus:
            x, y, z = source.velocity
            self._server[intent.attacker] = replace(source, velocity=(x * 0.6, y, z * 0.6), sprinting=False)
        return AttackEvent(intent, admitted, hit, velocity)

    def _overlap_direction(self) -> Tuple[float, float]:
        angle = self._rng.random() * math.tau
        return math.cos(angle), math.sin(angle)

    def _select_weapon(self, player: int, weapon: Weapon) -> None:
        self._server[player] = replace(self._server[player], weapon=weapon)

    def _set_server_block(self, player: int, blocking: bool, *, mapped_client: bool = False) -> None:
        state = self._server[player]
        self._server[player] = replace(state, damage=replace(state.damage, blocking=blocking),
                                       active_use_weapon=state.weapon if blocking and mapped_client else None)

    def _deliver_attack(self, event: AttackEvent) -> None:
        if not event.damage.accepted:
            return
        target = event.intent.target
        if event.damage.base_knockback:
            self._apply_client_hurt(target, event.damage.target.hurt_time)
        if event.velocity is not None:
            self._apply_client_velocity(event.velocity)
        self._apply_client_health(target, event.damage.target.health)

    def _apply_client_hurt(self, player: int, ticks: int) -> None:
        self._clients[player] = replace(self._clients[player], hurt_time=ticks)

    def _apply_client_velocity(self, update: VelocityUpdate) -> None:
        client = self._clients[update.target]
        self._clients[update.target] = replace(client, movement=apply_velocity_packet(client.movement, update.wire))

    def _apply_client_health(self, player: int, health: float) -> None:
        self._clients[player] = replace(self._clients[player], health=health)

    def _move_client(self, player: int, controls: MovementInput) -> MovementReport:
        state = self._clients[player]
        movement = step_movement(state.movement, controls, self._world,
                                 yaw=state.yaw, using_item=state.blocking)
        sprint = movement.sprinting
        sprint_change = sprint if sprint != state.reported_sprinting else None
        sneak = movement.sneaking
        sneak_change = sneak if sneak != state.reported_sneaking else None
        self._clients[player] = replace(state, movement=movement, reported_sprinting=sprint, head_yaw=state.yaw,
                                        reported_sneaking=sneak)
        return MovementReport(player, movement.position, movement.on_ground, state.yaw, state.pitch,
                              sprint_change, sneak_change)

    def _accept_movement(self, report: MovementReport, *, scheduled: bool = False) -> bool:
        player = report.player
        state = self._server[player]
        neighbor = self._server[1 - player]
        self._server[player], self._server[1 - player] = apply_server_movement(
            state, neighbor, report, self._world,
        )
        fresh_hurt = False
        if report.on_ground and state.fall_distance > 3.:
            current = self._server[player]
            result = resolve_fall_landing(current.damage, state.fall_distance,
                                          protection_draw=self._protection_rng.below)
            self._server[player] = replace(current, damage=result.target)
            fresh_hurt = result.kind is HitKind.FRESH
            if fresh_hurt:
                self._fall_velocity_pending.add(player)
            if result.accepted and not scheduled:
                self._apply_client_health(player, result.target.health)
                if fresh_hurt:
                    self._apply_client_hurt(player, result.target.hurt_time)
        if self._config.terrain is not None and report.feet[1] < self._config.terrain.void_y:
            current = self._server[player]
            self._server[player] = replace(current, damage=replace(current.damage, health=0.))
            self._voided.add(player)
            if not scheduled:
                self._apply_client_health(player, 0.)
        return fresh_hurt


def validate_action(action: DuelAction) -> None:
    if not isinstance(action.attack_presses, int) or action.attack_presses < 0:
        raise ValueError("attack presses must be a nonnegative integer")
    if action.weapon is not None and not isinstance(action.weapon, Weapon):
        raise ValueError("weapon must be a supported Weapon")
    if action.right_click is not None and (not isinstance(action.right_click, RightClick)
                                           or action.block or action.use_released is not None):
        raise ValueError("use RightClick input or the legacy block/release controls")
    if action.yaw is not None and not math.isfinite(action.yaw):
        raise ValueError("yaw must be finite")
    if action.pitch is not None and not -90 <= action.pitch <= 90:
        raise ValueError("pitch must be in [-90, 90]")


def apply_server_movement(
    state: ServerState, neighbor: ServerState, report: MovementReport, world: FlatGround | Terrain,
) -> Tuple[ServerState, ServerState]:
    """Apply one trusted vanilla-style report for ordinary flat Survival play."""
    sprint = state.sprinting if report.sprint_change is None else report.sprint_change
    sneak = state.sneaking if report.sneak_change is None else report.sneak_change
    # onUpdateEntity runs at the old pose and refreshes equipment attributes.
    travel = step_movement(
        ClientMovement(state.feet, state.velocity, state.on_ground, sprint_ticks=int(sprint)),
        MovementInput(sneak=sneak and isinstance(world, Terrain)), world, yaw=state.yaw, sprint_override=sprint,
    )
    velocity, other_velocity = resolve_player_push(
        CollisionBody(travel.position, travel.velocity),
        CollisionBody(neighbor.feet, neighbor.velocity, pushable=not neighbor.damage.dead),
        server_side=True,
    )

    # The handler rewinds transient travel position before using the packet.
    delta = tuple(b - a for a, b in zip(state.feet, report.feet))
    jumped = travel.on_ground and not report.on_ground and delta[1] > 0.0
    pushed = velocity != travel.velocity
    if jumped:
        velocity = jump_motion(velocity, yaw=report.yaw, sprinting=sprint)
    moved = world.move(state.feet, delta, edge_sneak=sneak and state.on_ground)
    velocity = tuple(0. if clipped else v for clipped, v in
                     zip((moved.clipped_x, moved.clipped_y, moved.clipped_z), velocity, strict=True))
    fall_distance = 0.0 if report.on_ground else state.fall_distance
    if not report.on_ground and delta[1] < 0.0:
        fall_distance = float32(fall_distance - delta[1])
    damage = tick_hurt_animation(state.damage)
    active_use = state.active_use_weapon
    if active_use is not None and active_use is not state.weapon:
        damage = replace(damage, blocking=False)
        active_use = None
    state = replace(
        state, feet=report.feet, on_ground=report.on_ground, velocity=velocity,
        yaw=report.yaw, pitch=report.pitch, sprinting=sprint, fall_distance=fall_distance,
        damage=damage, attack_attribute=attack_damage(state.weapon), head_yaw=state.yaw,
        airborne_dirty=state.airborne_dirty or jumped or pushed,
        active_use_weapon=active_use, visible_weapon=state.weapon, sneaking=sneak,
    )
    return state, replace(neighbor, velocity=other_velocity,
                          airborne_dirty=neighbor.airborne_dirty or other_velocity != neighbor.velocity)
