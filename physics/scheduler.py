"""Causal two-client scheduling over the flat-ground duel handlers."""

import heapq
from collections import deque
from dataclasses import dataclass, replace
from enum import Enum
from random import Random
from typing import Callable, Optional, Tuple, Union

from physics._math import Vec3, float32
from physics.damage import Weapon
from physics.client_feedback import ArmAnimation, ClientFeedback, Feedback, RemoteSwing
from physics.item_use import wear_sword
from physics.knockback import encode_velocity_packet, decode_velocity_packet
from physics.duel import (
    AttackIntent, ClientState, Duel, DuelAction, MovementReport, Observation, OpponentView,
    TickResult, VelocityUpdate, validate_action,
)
from physics.timing import ClientClock, LinkTiming, TICK_NS, TickClock, client_frames
from physics.tracking import PlayerTracker, RemoteFlags, RemoteHead, RemotePlayer, RemotePose


@dataclass(frozen=True)
class SelectWeapon:
    weapon: Weapon


@dataclass(frozen=True)
class SwordUse:
    active: bool


@dataclass(frozen=True)
class SprintAction:
    active: bool


@dataclass(frozen=True)
class SneakAction:
    active: bool


@dataclass(frozen=True)
class OwnSprintFlag:
    """Sprint bit in DataWatcher index 0 (S1C)."""
    active: bool


@dataclass(frozen=True)
class OwnSprintSpeed:
    """The sprint modifier in the movement-speed attribute (S20)."""
    active: bool


@dataclass(frozen=True)
class ArmSwing:
    """The C0A sent by the local swing call, including clicks on air."""


@dataclass(frozen=True)
class PlayerMovementPacket:
    on_ground: bool
    feet: Optional[Vec3]
    look: Optional[Tuple[float, float]]


@dataclass
class WalkingReports:
    feet: Vec3
    look: Tuple[float, float]
    ticks_since_position: int = 0

    def packet_for(self, report: MovementReport) -> PlayerMovementPacket:
        look = float32(report.yaw), float32(report.pitch)
        dx, dy, dz = (current - previous for current, previous in zip(report.feet, self.feet))
        moving = dx * dx + dy * dy + dz * dz > 0.0009 or self.ticks_since_position >= 20
        rotating = look != self.look
        if moving:
            self.feet = report.feet
        if rotating:
            self.look = look
        self.ticks_since_position = 0 if moving else self.ticks_since_position + 1
        return PlayerMovementPacket(report.on_ground, self.feet if moving else None, look if rotating else None)


@dataclass(frozen=True)
class HurtUpdate:
    ticks: int


@dataclass(frozen=True)
class RemoteHurt:
    ticks: int


@dataclass(frozen=True)
class HealthUpdate:
    health: float


@dataclass(frozen=True)
class SelectedStackReplacement:
    """Hotbar S2F payload; no slot denotes a diagnostic selected-stack replacement."""
    slot: Weapon | None = None
    damage: int = 0


Payload = Union[
    SelectWeapon, SwordUse, SprintAction, SneakAction, ArmSwing, AttackIntent, PlayerMovementPacket,
    HurtUpdate, HealthUpdate, SelectedStackReplacement, VelocityUpdate, OpponentView, RemotePose, RemoteFlags,
    RemoteHead, RemoteHurt, RemoteSwing, OwnSprintFlag, OwnSprintSpeed,
]


@dataclass(frozen=True)
class Packet:
    player: int
    to_server: bool
    payload: Payload


class Stage(Enum):
    GENERATED = "generated"
    DELIVERED = "delivered"
    PROCESSED = "processed"
    APPLIED = "applied"


@dataclass(frozen=True)
class PacketEvent:
    sequence: int
    time_ns: int
    stage: Stage
    packet: Packet
    sampled_delay_ns: Optional[int] = None


@dataclass(frozen=True)
class ClientTick:
    player: int
    tick: int
    time_ns: int
    state: ClientState


@dataclass(frozen=True)
class ScheduledTick:
    server: TickResult
    time_ns: int
    clients: Tuple[ClientTick, ...]
    packets: Tuple[PacketEvent, ...]


class DuelScheduler:
    """Own a fresh Duel and advance its event timeline one server tick at a time.

    Link profiles use independent seeded jitter per connection direction.
    A delay callback can instead provide one nonnegative sample per packet.
    """

    def __init__(
        self, duel: Duel, *, server_clock: TickClock = TickClock(),
        client_clocks: Tuple[ClientClock, ClientClock] = (TickClock(), TickClock()),
        delay_ns: Optional[Callable[[Packet, int], int]] = None,
        links: Optional[Tuple[LinkTiming, LinkTiming]] = None,
        timing_seed: int = 0,
        mapped_client: bool = True,
        client_order: Tuple[int, int] = (0, 1),
        client_feedback: bool = False,
    ):
        if len(client_clocks) != 2 or (links is not None and len(links) != 2):
            raise ValueError("expected a clock and link settings for each of the two clients")
        if links is not None and delay_ns is not None:
            raise ValueError("choose link settings or a delay callback")
        if type(timing_seed) is not int:
            raise ValueError("timing seed must be an integer")
        if tuple(sorted(client_order)) != (0, 1):
            raise ValueError("expected a client ordering of (0, 1) or (1, 0)")
        self.duel = duel
        self._combat_rules = duel._config.combat_rules
        self._client_order = client_order
        self._mapped_client = mapped_client
        if client_feedback and not mapped_client:
            raise ValueError("client feedback requires mapped packet-driven clients")
        self._feedback = ([ClientFeedback(p.movement.on_ground) for p in duel.clients]
                          if client_feedback else None)
        self._arm_server = [ArmAnimation(), ArmAnimation()] if client_feedback else None
        seed_rng = Random(timing_seed)
        frame_rngs = {p: Random(seed_rng.getrandbits(64)) for p in client_order}
        self._client_clocks = client_clocks
        self._frame_rngs = tuple(frame_rngs[p] for p in (0, 1))
        self._client_frames = [client_frames(clock, rng)
                               for clock, rng in zip(client_clocks, self._frame_rngs, strict=True)]
        self._next_frame = [next(frames) for frames in self._client_frames]
        self._server_rng = Random(seed_rng.getrandbits(64))
        self._link_rngs = {(player, to_server): Random(seed_rng.getrandbits(64))
                           for player in client_order for to_server in (True, False)}
        self._links = links
        self._swing_rngs = ({p: Random(seed_rng.getrandbits(64)) for p in client_order}
                            if client_feedback else None)
        self._client_ticks = [0, 0]
        self._next_server = server_clock.phase_ns
        self._server_clock = server_clock
        self._delay_ns = delay_ns
        self._transit = []
        self._sequence = 0
        self._lane_due = {}
        self._server_inbox = deque()
        self._client_inboxes = [deque(), deque()]
        self._views = [self._server_view(player) for player in (0, 1)]
        self._sent_views = self._views.copy()
        self._remotes = [RemotePlayer(duel.server[1 - player]) for player in (0, 1)] if mapped_client else None
        self._trackers = [PlayerTracker(state) for state in duel.server] if mapped_client else None
        self._sprint_speed_dirty = [False, False]
        self._sent_health = [state.damage.health for state in duel.server]
        self._sent_weapons = [state.weapon for state in duel.clients]
        self._local_slots = self._sent_weapons.copy()
        self._server_slots = self._sent_weapons.copy()
        self._local_wear = [{}, {}]
        self._server_wear = [{}, {}]
        self._dirty_slots = [set(), set()]
        self._reporters = [WalkingReports(state.movement.position, (float32(state.yaw), float32(state.pitch)))
                           for state in duel.clients]

    def observe(self, player: int) -> Observation:
        if player not in (0, 1):
            raise ValueError("player ID must be 0 or 1")
        other = self._views[player] if self._remotes is None else self._remotes[player].view
        return Observation(self.duel.clients[player], other)

    def feedback(self, player: int) -> Feedback:
        """Read only local signals applied by this player's decision boundary."""
        if self._feedback is None or player not in (0, 1):
            raise ValueError("feedback requires an enabled client and player 0 or 1")
        return self._feedback[player].sample()

    def step_observed(self, action_for: Callable[[int, int, Observation], DuelAction]) -> ScheduledTick:
        """Give the controller only the client state and last applied opponent view."""
        return self.step(lambda player, tick: action_for(player, tick, self.observe(player)))

    def step(self, action_for: Callable[[int, int], DuelAction]) -> ScheduledTick:
        """Sample inputs at each client clock. Client tick indices start at zero."""
        exchange = self.step_inputs()
        action = None
        while True:
            try:
                request = exchange.send(action)
            except StopIteration as end:
                return end.value
            action = action_for(*request)

    def step_inputs(self):
        """Yield (player, tick) at each input boundary, accept an action via send.

        This is the same scheduling path used by step(). Independent duels may
        suspend here to batch inference. Never drive two steps on one scheduler.
        """
        if self.duel.outcome is not None:
            raise RuntimeError("duel has ended")
        self._events = []
        completed = []
        while True:
            now = min(self._next_server, *(time for time, _ in self._next_frame))
            if self._transit:
                now = min(now, self._transit[0][0])
            self._deliver(now)
            for player in self._client_order:
                deadline, count = self._next_frame[player]
                if now != deadline:
                    continue
                self._apply_inbound(player, now)
                for _ in range(count):
                    tick = self._client_ticks[player]
                    if self._feedback is not None:
                        before = self.duel.clients[player].movement
                    action = yield player, tick
                    self._generate_client(player, action, now)
                    if self._feedback is not None:
                        feedback = self._feedback[player]
                        feedback.update_movement(before, self.duel.clients[player].movement)
                        feedback.swing.tick()
                    if self._remotes is not None:
                        self._remotes[player].tick()
                    completed.append(ClientTick(player, tick, now, self.duel.clients[player]))
                    self._client_ticks[player] += 1
                self._next_frame[player] = next(self._client_frames[player])
            self._deliver(now)
            if now == self._next_server:
                result = self._process_server(now)
                self._next_server += self._server_clock.interval_after(result.tick - 1, self._server_rng)
                self._deliver(now)
                return ScheduledTick(result, now, tuple(completed), tuple(self._events))

    def _send(self, packet: Packet, now: int) -> None:
        lane = packet.player, packet.to_server
        if self._links is not None:
            # Added experimental S0B traffic must not shift RNG draws for the established packet types.
            # Its actual delivery still shares the connection FIFO and can queue later packets.
            rng = (self._swing_rngs[packet.player] if isinstance(packet.payload, RemoteSwing) else self._link_rngs[lane])
            delay = self._links[packet.player].sample(packet.to_server, rng)
        else:
            delay = 0 if self._delay_ns is None else self._delay_ns(packet, now)
        if type(delay) is not int or delay < 0:
            raise ValueError("packet delay must be a nonnegative integer")
        due = max(now + delay, self._lane_due.get(lane, now))
        self._lane_due[lane] = due
        sequence = self._sequence
        self._sequence += 1
        heapq.heappush(self._transit, (due, sequence, packet))
        self._events.append(PacketEvent(sequence, now, Stage.GENERATED, packet, sampled_delay_ns=delay))

    def _deliver(self, now: int) -> None:
        while self._transit and self._transit[0][0] == now:
            _, sequence, packet = heapq.heappop(self._transit)
            inbox = self._server_inbox if packet.to_server else self._client_inboxes[packet.player]
            inbox.append((sequence, packet))
            self._events.append(PacketEvent(sequence, now, Stage.DELIVERED, packet))

    def _generate_client(self, player: int, action: DuelAction, now: int) -> None:
        validate_action(action)
        prior = self.duel.clients[player]
        if prior.health <= 0:
            return
        slot = self._local_slots[player]
        self._sync_weapon(player, slot, now)
        if action.weapon is not None:
            slot = self._local_slots[player] = action.weapon
            if self._local_wear[player].get(slot) == -1:
                action = replace(action, weapon=Weapon.EMPTY_HAND)
        prepared = self.duel._prepare_input(player, action, self.observe(player).opponent,
                                            mapped_client=self._mapped_client)
        click = prepared.attack
        if prepared.use_released:
            self._sync_weapon(player, slot, now)
            self._send(Packet(player, True, SwordUse(False)), now)
        for index in range(click.swing_calls if self._mapped_client else len(click.attempts)):
            if self._mapped_client:
                self._send(Packet(player, True, ArmSwing()), now)
            if index < len(click.attempts):
                self._sync_weapon(player, slot, now)
                self._send(Packet(player, True, AttackIntent(player, click.attempts[index])), now)
                if self._mapped_client:
                    self.duel._predict_client_attack(player)
                    if self._combat_rules.unbreakable_equipment:
                        continue
                    wear = wear_sword(slot, self._local_wear[player].get(slot, 0))
                    if slot is not Weapon.EMPTY_HAND:
                        self._local_wear[player][slot] = wear
                    if wear == -1:
                        # The local prediction can break the stack before right-click dispatch.
                        self.duel._clients[player] = replace(self.duel.clients[player],
                                                             weapon=Weapon.EMPTY_HAND, blocking=False)
        for _ in range(prepared.use_starts if self.duel.clients[player].blocking else 0):
            self._sync_weapon(player, slot, now)
            self._send(Packet(player, True, SwordUse(True)), now)
        if (self._combat_rules.synchronize_blocking and prior.blocking
                and not self.duel.clients[player].blocking and not prepared.use_released):
            # Experimental ruleset: send an ordinary release through the existing FIFO
            # at the implicit local clear boundary, before the next movement report.
            self._sync_weapon(player, slot, now)
            self._send(Packet(player, True, SwordUse(False)), now)
        report = self.duel._move_client(player, action.movement)
        if report.sprint_change is not None:
            self._send(Packet(player, True, SprintAction(report.sprint_change)), now)
        if report.sneak_change is not None:
            self._send(Packet(player, True, SneakAction(report.sneak_change)), now)
        self._send(Packet(player, True, self._reporters[player].packet_for(report)), now)

    def _sync_weapon(self, player: int, weapon: Weapon, now: int) -> None:
        if self._sent_weapons[player] is not weapon:
            self._send(Packet(player, True, SelectWeapon(weapon)), now)
            self._sent_weapons[player] = weapon

    def _process_server(self, now: int) -> TickResult:
        ordered = []
        metadata_dirty, speed_dirty = [False, False], self._sprint_speed_dirty
        while self._server_inbox:
            sequence, packet = self._server_inbox.popleft()
            self._events.append(PacketEvent(sequence, now, Stage.PROCESSED, packet))
            player, payload = packet.player, packet.payload
            state = self.duel.server[player]
            if isinstance(payload, AttackIntent):
                attack = self.duel._resolve_attack(payload)
                ordered.append(attack)
                if (self._mapped_client and attack.damage.accepted and state.weapon is not Weapon.EMPTY_HAND
                        and not self._combat_rules.unbreakable_equipment):
                    slot = self._server_slots[player]
                    wear = wear_sword(slot, self._server_wear[player].get(slot, 0))
                    self._server_wear[player][slot] = wear
                    self._dirty_slots[player].add(slot)
                    if wear == -1:
                        self.duel._select_weapon(player, Weapon.EMPTY_HAND)
                if attack.damage.base_knockback:
                    self._send(Packet(payload.target, False, HurtUpdate(attack.damage.target.hurt_time)), now)
                    if self._mapped_client:
                        self._send(Packet(payload.attacker, False, RemoteHurt(attack.damage.target.hurt_time)), now)
                if attack.velocity is not None:
                    self._send(Packet(payload.target, False, attack.velocity), now)
            elif isinstance(payload, PlayerMovementPacket):
                feet = state.feet if payload.feet is None else payload.feet
                yaw, pitch = (state.yaw, state.pitch) if payload.look is None else payload.look
                report = MovementReport(player, feet, payload.on_ground, yaw, pitch, None)
                fresh_fall = False
                if not state.damage.dead:
                    fresh_fall = self.duel._accept_movement(report, scheduled=True)
                    if self._arm_server is not None:
                        self._arm_server[player].tick()
                ordered.append(report)
                # A queued report can reach onUpdateEntity after lethal damage.
                # The final health send does not require another live travel step.
                after_movement = self.duel.server[player].damage
                # S06 in onUpdateEntity precedes handleFalling.
                health = 0. if player in self.duel._voided else state.damage.health
                if health != self._sent_health[player]:
                    self._send(Packet(player, False, HealthUpdate(health)), now)
                    self._sent_health[player] = health
                if fresh_fall:
                    self._send(Packet(player, False, HurtUpdate(after_movement.hurt_time)), now)
                    if self._mapped_client:
                        self._send(Packet(1-player, False, RemoteHurt(after_movement.hurt_time)), now)
            elif not state.damage.dead:
                if isinstance(payload, ArmSwing) and self._arm_server is not None:
                    if self._arm_server[player].swing():
                        self._send(Packet(1 - player, False, RemoteSwing()), now)
                elif isinstance(payload, SelectWeapon):
                    self._server_slots[player] = payload.weapon
                    held = (Weapon.EMPTY_HAND if self._server_wear[player].get(payload.weapon) == -1
                            else payload.weapon)
                    self.duel._select_weapon(player, held)
                elif isinstance(payload, SwordUse):
                    if not payload.active or state.weapon is not Weapon.EMPTY_HAND:
                        self.duel._set_server_block(player, payload.active, mapped_client=self._mapped_client)
                elif isinstance(payload, SprintAction):
                    self.duel._server[player] = replace(state, sprinting=payload.active)
                elif isinstance(payload, SneakAction):
                    self.duel._server[player] = replace(state, sneaking=payload.active)

            after = self.duel.server[player]
            sprint_changed = after.sprinting != state.sprinting
            speed_dirty[player] |= sprint_changed or (isinstance(payload, SprintAction) and payload.active and not state.damage.dead)
            metadata_dirty[player] |= sprint_changed or after.sneaking != state.sneaking

        result = self.duel._finish_tick(ordered)
        # The normal player tick scans changed container slots after the queued handlers.
        for player in self._client_order:
            dirty = self._dirty_slots[player]
            if not dirty:
                continue
            for slot in Weapon:
                if slot in dirty:
                    self._send(Packet(player, False, SelectedStackReplacement(
                        slot, self._server_wear[player][slot])), now)
            dirty.clear()
        for player in self._client_order:
            if self._trackers is not None:
                state = self.duel.server[player]
                tracker = self._trackers[player]
                scans = (tracker.age % 2 == 0 or state.airborne_dirty or metadata_dirty[player]
                         or tracker.flags_at(state) != tracker.flags)
                for update in tracker.tick(state, metadata_dirty=metadata_dirty[player]):
                    if isinstance(update, RemoteHead):
                        self._send_own_sprint(player, state.sprinting, metadata_dirty[player], speed_dirty[player], now)
                        metadata_dirty[player] = speed_dirty[player] = False
                    self._send(Packet(1 - player, False, update), now)
                if scans:
                    self._send_own_sprint(player, state.sprinting, metadata_dirty[player], speed_dirty[player], now)
                    speed_dirty[player] = False
                if state.airborne_dirty:
                    self.duel._server[player] = replace(state, airborne_dirty=False)
            else:
                view = self._server_view(player)
                if view != self._sent_views[player]:
                    self._send(Packet(player, False, view), now)
                    self._sent_views[player] = view
            if player in self.duel._fall_velocity_pending:
                wire = encode_velocity_packet(self.duel.server[player].velocity)
                self._send(Packet(player, False, VelocityUpdate(player, wire)), now)
                self.duel._fall_velocity_pending.remove(player)
        return result

    def _send_own_sprint(self, player, sprinting, metadata_dirty, speed_dirty, now):
        if metadata_dirty:
            self._send(Packet(player, False, OwnSprintFlag(sprinting)), now)
        if speed_dirty:
            self._send(Packet(player, False, OwnSprintSpeed(sprinting)), now)

    def _server_view(self, player: int) -> OpponentView:
        state = self.duel.server[1 - player]
        return OpponentView(state.feet, state.yaw, state.pitch, state.on_ground, state.sprinting,
                            state.weapon, state.damage.blocking, state.damage.hurt_time,
                            armor=state.armor, sneaking=state.sneaking)

    def _apply_inbound(self, player: int, now: int) -> None:
        inbox = self._client_inboxes[player]
        feedback = self._feedback[player] if self._feedback is not None else None
        if feedback is not None:
            feedback.time = now
        while inbox:
            sequence, packet = inbox.popleft()
            self._events.append(PacketEvent(sequence, now, Stage.APPLIED, packet))
            payload = packet.payload
            if isinstance(payload, VelocityUpdate):
                self.duel._apply_client_velocity(payload)
                if feedback is not None:
                    feedback.receive_velocity(decode_velocity_packet(payload.wire), now)
            elif isinstance(payload, (OwnSprintFlag, OwnSprintSpeed)):
                state = self.duel.clients[player]
                motion = state.movement
                if isinstance(payload, OwnSprintFlag):
                    speed = motion.sprinting if motion.sprint_speed is None else motion.sprint_speed
                    air = motion.sprinting if motion.air_sprinting is None else motion.air_sprinting
                    motion = replace(motion, sprint_flag=payload.active, sprint_speed=speed, air_sprinting=air)
                else:
                    motion = replace(motion, sprint_speed=payload.active)
                self.duel._clients[player] = replace(state, movement=motion)
            elif isinstance(payload, HurtUpdate):
                self.duel._apply_client_hurt(player, payload.ticks)
            elif isinstance(payload, HealthUpdate):
                if feedback is not None:
                    feedback.receive_health(self.duel.clients[player].health, payload.health, now)
                self.duel._apply_client_health(player, payload.health)
            elif isinstance(payload, SelectedStackReplacement):
                # EntityPlayer.onUpdate notices a different object after click dispatch.
                state = self.duel.clients[player]
                if payload.slot is not None:
                    self._local_wear[player][payload.slot] = payload.damage
                if payload.slot is None or payload.slot is self._local_slots[player]:
                    held = state.weapon if payload.slot is None else (
                        Weapon.EMPTY_HAND if payload.damage == -1 else payload.slot)
                    self.duel._clients[player] = replace(state, weapon=held, use_stack_replaced=state.blocking)
            elif isinstance(payload, OpponentView):
                self._views[player] = payload
            elif isinstance(payload, RemotePose):
                self._remotes[player].apply_pose(payload)
                if feedback is not None:
                    feedback.pose_at = now
            elif isinstance(payload, RemoteSwing):
                feedback.receive_swing(now)
            elif isinstance(payload, RemoteFlags):
                self._remotes[player].apply_flags(payload)
            elif isinstance(payload, RemoteHead):
                self._remotes[player].apply_head(payload)
            elif isinstance(payload, RemoteHurt):
                self._remotes[player].hurt(payload.ticks)
