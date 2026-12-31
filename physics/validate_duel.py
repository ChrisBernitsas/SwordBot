"""Replay two localhost recorder streams against a paired authoritative trace."""

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass, field
import json
import math
from pathlib import Path
from statistics import median

from physics.damage import MeleeAttacker, PlayerDamageState, Weapon, attack_damage, resolve_melee_attempt
from physics.duel import (
    AttackEvent, Duel, DuelAction, DuelConfig, MovementReport, PlayerSetup, ServerState, TargetingYaw, VelocityUpdate,
    apply_server_movement,
)
from physics.knockback import add_sprint_knockback, encode_velocity_packet, melee_knockback
from physics.movement import ClientMovement, FlatGround, MovementInput, apply_velocity_packet, step_movement

from physics.scheduler import DuelScheduler, HealthUpdate, Stage
from physics.trace_timing import timing_details
from physics.terrain import BlockVolume, Platform, Terrain


ITEMS = {
    0: Weapon.EMPTY_HAND, 268: Weapon.WOOD_SWORD, 283: Weapon.GOLD_SWORD,
    272: Weapon.STONE_SWORD, 267: Weapon.IRON_SWORD, 276: Weapon.DIAMOND_SWORD,
}


def iter_trace(path, schema, reason, *, allow_incomplete=False):
    """Stream a capture while checking its sequence, clock and termination."""
    last_elapsed = None
    row = None
    with Path(path).open(encoding="utf-8") as stream:
        for seq, line in enumerate(stream):
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                if allow_incomplete and row is not None and not line.endswith("\n"):
                    break
                raise
            if seq == 0 and (row["type"] != "start" or row.get("schema") != schema):
                raise ValueError(f"{path}: expected a schema {schema} start")
            if row["seq"] != seq or row["type"] == "capture_error":
                raise ValueError(f"{path}: invalid capture at row {seq + 1}")
            elapsed = row["elapsed_ns"]
            if last_elapsed is not None and elapsed < last_elapsed:
                raise ValueError(f"{path}: elapsed clock regressed at row {seq + 1}")
            last_elapsed = elapsed
            yield row
    end_reasons = reason if isinstance(reason, tuple) else (reason,)
    if row is None or (not allow_incomplete and (row["type"] != "end" or row.get("reason") not in end_reasons)):
        raise ValueError(f"{path}: expected a clean schema {schema} trace ending with {reason}")


def read_trace(path, schema, reason, *, allow_incomplete=False):
    return list(iter_trace(path, schema, reason, allow_incomplete=allow_incomplete))


def index_client(rows):
    ticks = {}
    attacks = []
    velocity = []
    for row in rows:
        if row["type"] == "attack":
            attacks.append(row["target"])
        elif row["type"] == "velocity" and row["id"] == rows[0]["me"]:
            velocity.append(tuple(row["raw"]))
        elif row["type"] == "tick":
            if row["tick"] != len(ticks):
                raise ValueError("client tick sequence is discontinuous")
            ticks[row["tick"]] = row, tuple(attacks), tuple(velocity)
            attacks = []
            velocity = []
    return ticks


def by_id(row):
    states = {state["id"]: state for state in row["states"]}
    if len(states) != 2:
        raise ValueError("server row must contain two unique players")
    return states


def damage_state(state):
    return PlayerDamageState(
        health=state["health"], hurt_resistant_time=state["resistance"],
        max_hurt_resistant_time=state["max_resistance"], hurt_time=state["hurt"],
        last_damage=state["last_damage"], armor_points=state["armor"], blocking=state["blocking"],
    )


def weapon(item):
    if item not in ITEMS:
        raise ValueError(f"unsupported item ID {item}, use only empty hands and unenchanted swords")
    return ITEMS[item]


@dataclass
class Metrics:
    errors: dict = field(default_factory=lambda: defaultdict(list))
    flags: Counter = field(default_factory=Counter)
    counts: Counter = field(default_factory=Counter)

    def compare(self, name, actual, predicted):
        self.counts[name] += 1
        self.flags[name] += actual != predicted

    def difference(self, name, actual, predicted):
        error = math.dist(actual, predicted) if isinstance(actual, (list, tuple)) else abs(actual - predicted)
        self.errors[name].append(error)

    def report(self):
        lines = []
        for name, values in sorted(self.errors.items()):
            rms = math.sqrt(sum(value * value for value in values) / len(values))
            lines.append(f"{name}: n={len(values)} RMS={rms:.8g} max={max(values):.8g} final={values[-1]:.8g}")
        for name, count in sorted(self.counts.items()):
            lines.append(f"{name}: {self.flags[name]}/{count} mismatches")
        return lines


def inspect_attacks(rows, metrics, attributes=None):
    """Separate same-input mechanics checks from the open-loop duel prediction."""
    context = None
    if attributes is None:
        attributes = {}
    for row in rows:
        kind = row["type"]
        if kind == "living_begin":
            player = row["player"]
            attributes[player] = attack_damage(weapon(by_id(row)[player]["item"]))
        if kind == "attack_begin":
            if context is not None:
                raise ValueError("nested server attack handler")
            context = row, None, None, None
        elif context is None:
            continue
        else:
            begin, damage, accepted, velocity = context
            source, target = begin["player"], begin["target"]
            if kind == "damage_begin" and row["player"] == target and row["attacker"] == source:
                damage = row
            if kind == "damage_end" and row["player"] == target and row["attacker"] == source:
                accepted = row["accepted"]
            if kind == "velocity_send" and row["player"] == target and row["target"] == target:
                velocity = row["raw"]
            if kind != "attack_end":
                context = begin, damage, accepted, velocity
                continue
            if (row["player"], row["target"]) != (source, target):
                raise ValueError("mismatched server attack handler")
            context = None
            if damage is None:
                continue
            if accepted is None:
                raise ValueError("missing server damage return")
            states = by_id(damage)
            a, b = states[source], states[target]
            attacker = MeleeAttacker(weapon(a["item"]), a["sprinting"], a["fall"], a["ground"],
                                     attack_attribute=attributes.get(source))
            result = resolve_melee_attempt(attacker, damage_state(b))
            after = by_id(row)[target]
            metrics.compare("same-input damage acceptance", accepted, result.accepted)
            metrics.difference("same-input raw damage (HP)", damage["incoming"], result.incoming_damage)
            metrics.difference("same-input final health (HP)", after["health"], result.target.health)
            metrics.compare("same-input resistance", after["resistance"], result.target.hurt_resistant_time)
            metrics.compare("same-input velocity presence", velocity is not None, result.sends_velocity)
            retained = b["motion"]
            if result.sprint_bonus and not result.sends_velocity:
                retained = add_sprint_knockback(retained, a["yaw"])
            metrics.difference("same-input retained motion (blocks/tick)", after["motion"], retained)
            if velocity is None or not result.sends_velocity:
                continue
            # The overlap direction is hidden. With a fallback only Y is comparable.
            overlap = False

            def overlap_direction():
                nonlocal overlap
                overlap = True
                return 1, 0

            vector = melee_knockback(a["pos"], b["pos"], b["motion"], attacker_yaw=a["yaw"],
                                     sprinting=result.sprint_bonus, overlap_direction=overlap_direction)
            encoded = encode_velocity_packet(vector)
            if overlap:
                metrics.difference("same-input overlap Y (wire units)", velocity[1], encoded[1])
            else:
                metrics.difference("same-input velocity (wire units)", velocity, encoded)
    if context is not None:
        raise ValueError("unterminated server attack handler in comparison window")


def server_state(state):
    return ServerState(tuple(state["pos"]), tuple(state["motion"]), state["ground"],
                       state["yaw"], state["pitch"], state["sprinting"], state["fall"],
                       weapon(state["item"]), damage_state(state), attack_damage(weapon(state["item"])),
                       sneaking=state.get("sneaking", False))


def inspect_moves(rows, metrics, floor_height, terrain=None):
    """Compare the shadow step at each complete movement-handler boundary."""
    begin = None
    world = terrain if terrain is not None else FlatGround(floor_height)
    for row in rows:
        if row["type"] == "move_begin":
            if begin is not None:
                raise ValueError("nested server movement handler")
            begin = row
        elif row["type"] == "move_end":
            if begin is None or row["player"] != begin["player"]:
                raise ValueError("mismatched server movement handler")
            player = row["player"]
            old, new = by_id(begin), by_id(row)
            neighbor = next(entity for entity in old if entity != player)
            start, other = server_state(old[player]), server_state(old[neighbor])
            end = new[player]
            # The real accepted report is used only in this isolated comparison.
            report = MovementReport(player, tuple(end["pos"]), end["ground"], end["yaw"], end["pitch"], None)
            predicted, predicted_other = apply_server_movement(start, other, report, world)
            metrics.difference("same-input shadow mover motion (blocks/tick)", end["motion"], predicted.velocity)
            metrics.difference("same-input shadow neighbor motion (blocks/tick)",
                               new[neighbor]["motion"], predicted_other.velocity)
            begin = None
    if begin is not None:
        raise ValueError("unterminated server movement handler in comparison window")


def client_input_edges(rows):
    """Count raw attack presses and release callbacks by their client tick."""
    attacks = Counter()
    use_releases = set()
    for row in rows:
        if row["type"] == "input" and row["binding"] == "attack" and row["down"]:
            attacks[row["tick"]] += 1
        elif row["type"] == "input" and row["binding"] == "use" and not row["down"]:
            use_releases.add(row["tick"])
    return attacks, use_releases


def action(row, presses, opponent, block_source, *, attack_edges=None, use_released=None, mapped_client=False):
    keys = row["keys"]
    return DuelAction(
        movement=MovementInput(keys["w"], keys["s"], keys["a"], keys["d"], keys["jump"], keys["sprint"],
                               keys.get("sneak", False)),
        yaw=row["me"]["yaw" if mapped_client else "headYaw"], pitch=row["me"]["pitch"], attack_presses=presses.count(opponent) if attack_edges is None else attack_edges,
        attack_held=keys["attack"], block=row["me"]["blocking"] if block_source == "observed" else keys["use"],
        use_released=use_released,
        weapon=weapon(row["item"]),
    )


def replay(server, clients, after, count, floor_height, seed, block_source="key", schedule="causal",
           attack_source="wire", mapped_client=True, observation_sample=None, *, targeting_yaw=TargetingYaw.HEAD,
           terrain=None):
    ids = tuple(rows[0]["me"] for rows in clients)
    if ids[0] == ids[1]:
        raise ValueError("the two client captures must represent distinct players")
    client_ticks = tuple(index_client(rows) for rows in clients)
    if terrain is not None and any("sneak" not in row["keys"]
                                   for ticks in client_ticks for row, _, _ in ticks.values()):
        raise ValueError("terrain replay requires client key snapshots with sneak")
    edges = tuple(client_input_edges(rows) for rows in clients)
    if (block_source == "edge" or attack_source == "edge") and not all(r[0].get("timing") for r in clients):
        raise ValueError("input-edge replay requires timing captures from both clients")
    compare_health_packets = all(r[0].get("timing") for r in clients) and any(
        row["type"] == "health_send" for row in server
    )
    server_ticks = {}
    events = defaultdict(list)
    for row in server[1:-1]:
        events[row["tick"]].append(row)
        if row["type"] == "tick_end":
            server_ticks[row["tick"]] = row

    server_anchor, *client_anchors = after
    for offset in range(count + 1):
        if server_anchor + offset not in server_ticks or any(
            anchor + offset not in ticks for anchor, ticks in zip(client_anchors, client_ticks)
        ):
            raise ValueError(f"missing complete aligned tick at offset {offset}")
    baseline = by_id(server_ticks[server_anchor])
    if set(baseline) != set(ids):
        raise ValueError("server and client entity IDs differ")

    setups = []
    for player, ticks, anchor in zip(ids, client_ticks, client_anchors):
        own = ticks[anchor][0]
        s = baseline[player]
        if (s["resistance"] or s["sprinting"] or own["me"]["sprinting"]
                or not own["me"]["ground"] or not s["ground"] or own["me"]["blocking"] != s["blocking"]):
            raise ValueError("choose a settled baseline outside hurt resistance and sprint, with matching block state")
        setups.append(PlayerSetup(
            ClientMovement(tuple(own["me"]["pos"]), tuple(own["motion"]), own["me"]["ground"],
                           sneaking=own["me"].get("sneaking", False)),
            damage_state(s), weapon(s["item"]), own["me"]["yaw"], own["me"]["pitch"], s["fall"],
            tuple(s["motion"]),
        ))
    duel = Duel(*setups, seed=seed, config=DuelConfig(floor_height=floor_height, max_ticks=count,
                                                    targeting_yaw=targeting_yaw, terrain=terrain))
    scheduler = DuelScheduler(duel, mapped_client=mapped_client) if schedule == "causal" else None
    metrics = Metrics()
    ordering = []
    actual_health_packets = defaultdict(list)
    modeled_health_packets = defaultdict(list)
    compared = 0
    attributes = {player: attack_damage(weapon(state["item"])) for player, state in baseline.items()}
    for offset in range(1, count + 1):
        tick = server_anchor + offset
        rows = events[tick]
        inspect_attacks(rows, metrics, attributes)
        inspect_moves(rows, metrics, floor_height, terrain)
        health_by_player = defaultdict(list)
        if compare_health_packets:
            for row in rows:
                if row["type"] == "health_send":
                    health_by_player[row["player"]].append(row["health"])
                    actual_health_packets[row["player"]].append(row["health"])
        actual_server = by_id(server_ticks[tick])
        attack_ids = [(r["player"], r["target"]) for r in rows if r["type"] == "attack_begin"]
        wire = [(r["target"], tuple(r["raw"])) for r in rows
                if r["type"] == "velocity_send" and r["player"] == r["target"]]
        if attack_ids:
            phases = [f'{r["type"]}:{r["player"]}' for r in rows
                      if r["type"] not in ("tick_begin", "tick_end")]
            ordering.append((tick, phases))

        if duel.outcome is not None:
            continue

        observed = [ticks[anchor + offset] for anchor, ticks in zip(client_anchors, client_ticks)]

        def input_at(player, client_tick):
            index = client_anchors[player] + client_tick + 1
            row, presses, _ = client_ticks[player][index]
            attack_edges, use_releases = edges[player]
            return action(row, presses, ids[1 - player], block_source,
                          attack_edges=attack_edges[index] if attack_source == "edge" else None,
                          use_released=index in use_releases if block_source == "edge" else None,
                          mapped_client=mapped_client and scheduler is not None)

        if scheduler is None:
            result = duel.step(*(input_at(i, offset - 1) for i in range(2)))
            predicted_clients = duel.clients
        else:
            frame = scheduler.step(input_at)
            result = frame.server
            predicted_clients = tuple(tick.state for tick in sorted(frame.clients, key=lambda tick: tick.player))
        compared += 1
        predicted_ids = [(ids[e.intent.attacker], ids[e.intent.target]) for e in result.attacks]
        predicted_wire = [(ids[e.velocity.target], e.velocity.wire) for e in result.attacks if e.velocity is not None]
        actual_handlers = [(row["type"], row["player"]) for row in rows
                           if row["type"] in ("attack_begin", "move_begin")]
        predicted_handlers = [
            ("attack_begin", ids[event.intent.attacker]) if isinstance(event, AttackEvent)
            else ("move_begin", ids[event.player]) for event in result.events
        ]
        metrics.compare("ordered attack and move handlers per tick", actual_handlers, predicted_handlers)
        metrics.compare("ordered attack IDs per tick", attack_ids, predicted_ids)
        metrics.compare("ordered S12 wires per tick", wire, predicted_wire)
        for i, ((local, _, received), client, state) in enumerate(zip(observed, predicted_clients, duel.server)):
            s = actual_server[ids[i]]
            label = "AB"[i]
            moves = sum(kind == "move_begin" and player == ids[i] for kind, player in actual_handlers)
            metrics.compare(f"{label} movement report count per tick", moves,
                            sum(report.player == i for report in result.reports))
            if scheduler is not None:
                applied = tuple(e.packet.payload.wire for e in frame.packets
                                if e.stage is Stage.APPLIED and e.packet.player == i
                                and isinstance(e.packet.payload, VelocityUpdate))
                metrics.compare(f"{label} client S12 receive vs modeled application per tick", received, applied)
                if compare_health_packets:
                    health = tuple(health_by_player[ids[i]])
                    sent = tuple(e.packet.payload.health for e in frame.packets if e.stage is Stage.GENERATED
                                 and e.packet.player == i and isinstance(e.packet.payload, HealthUpdate))
                    modeled_health_packets[ids[i]].extend(sent)
                    metrics.compare(f"{label} server S06 sends per tick", health, sent)
            metrics.compare(f"{label} capture S12 send/receive per aligned tick",
                            tuple(raw for target, raw in wire if target == ids[i]), received)
            metrics.difference(f"{label} client position (blocks)", local["me"]["pos"], client.movement.position)
            metrics.difference(f"{label} client motion (blocks/tick)", local["motion"], client.movement.velocity)
            metrics.difference(f"{label} client health (HP)", local["health"], client.health)
            metrics.difference(f"{label} server position (blocks)", s["pos"], state.feet)
            metrics.difference(f"{label} server motion (blocks/tick)", s["motion"], state.velocity)
            metrics.difference(f"{label} server health (HP)", s["health"], state.damage.health)
            metrics.compare(f"{label} server resistance", s["resistance"], state.damage.hurt_resistant_time)
            if scheduler is not None:
                remote = next((other for other in local.get("others", ()) if other["id"] == ids[1 - i]), None)
                if remote is not None:
                    view = scheduler.observe(i).opponent
                    if observation_sample is not None:
                        observation_sample(label, local, remote, view)
                    metrics.difference(f"{label} observed opponent position (blocks)", remote["pos"], view.feet)
                    metrics.difference(f"{label} observed opponent yaw (degrees)", 0,
                                       (view.yaw - remote["yaw"] + 180) % 360 - 180)
            for flag in ("sprinting", "blocking", "ground"):
                client_flag = {"sprinting": client.movement.sprinting, "blocking": client.blocking,
                               "ground": client.movement.on_ground}[flag]
                server_flag = {"sprinting": state.sprinting, "blocking": state.damage.blocking,
                               "ground": state.on_ground}[flag]
                metrics.compare(f"{label} client {flag}", local["me"][flag], client_flag)
                metrics.compare(f"{label} server {flag}", s[flag], server_flag)
                metrics.compare(f"{label} capture client/server {flag}", local["me"][flag], s[flag])
    if scheduler is not None and compare_health_packets:
        for label, player in zip("AB", ids):
            actual, predicted = actual_health_packets[player], modeled_health_packets[player]
            metrics.compare(f"{label} ordered server S06 stream across full window", actual, predicted)
            metrics.difference(f"{label} server S06 zero-HP send count across full window",
                               actual.count(0.0), predicted.count(0.0))
    return metrics, ordering, compared


def packet_trajectories(rows, floor_height, limit=20, *, terrain=None):
    """Seed at the preceding client tick and replay passive ticks once per wire update."""
    world = terrain if terrain is not None else FlatGround(floor_height)
    target = rows[0]["me"]
    pre = None
    active = None
    results = []
    for row in rows:
        if row["type"] == "velocity" and row["id"] == target and pre is not None:
            state = ClientMovement(tuple(pre["me"]["pos"]), tuple(pre["motion"]), pre["me"]["ground"])
            active = apply_velocity_packet(state, tuple(row["raw"])) if not pre["me"]["sprinting"] else None
            samples = []
            results.append((row["seq"], samples))
        elif row["type"] == "tick":
            pre = row
            controlled = any(row["keys"][key] for key in ("w", "s", "a", "d", "jump"))
            if active is None or controlled or len(samples) >= limit:
                active = None
                continue
            actual = row["me"]
            active = step_movement(active, MovementInput(sneak=bool(row["keys"].get("sneak"))), world, yaw=actual["yaw"],
                                   using_item=actual["blocking"])
            samples.append((math.dist(active.position, actual["pos"]), math.dist(active.velocity, row["motion"]),
                            actual["ground"], active.on_ground))
    return results


def timing_report(server, clients):
    """Summarize observed timing independently of simulator inputs."""
    for label, rows, boundary in (("server", server, "tick_begin"),
                                   ("A", clients[0], "tick"), ("B", clients[1], "tick")):
        times = [row["elapsed_ns"] for row in rows if row["type"] == boundary]
        gaps = [(right - left) / 1e6 for left, right in zip(times, times[1:])]
        if gaps:
            yield (f"{label} tick intervals (ms): n={len(gaps)} min={min(gaps):.3f} "
                   f"median={median(gaps):.3f} max={max(gaps):.3f} "
                   f"<1ms={sum(gap < 1 for gap in gaps)} >75ms={sum(gap > 75 for gap in gaps)}")
    moves = Counter((row["tick"], row["player"]) for row in server if row["type"] == "move_begin")
    ticks = [row["tick"] for row in server if row["type"] == "tick_end"]
    for label, rows in zip("AB", clients):
        player = rows[0]["me"]
        yield f"{label} reports per server tick: {dict(sorted(Counter(moves[tick, player] for tick in ticks).items()))}"
        block = Counter((row["keys"]["use"], row["me"]["blocking"]) for row in rows if row["type"] == "tick")
        yield f"{label} (held use, active block) samples: {dict(sorted(block.items()))}"
        if rows[0].get("timing"):
            counts = Counter(row["type"] for row in rows)
            yield (f"{label} timing rows (whole capture): "
                   + ", ".join(f"{kind}={counts[kind]}" for kind in
                               ("tick_start", "input", "move_send", "slot_send", "use_send", "release_send", "health_receive")))
            yield from timing_details(label, rows, server)
            continue
        sends = [row for row in rows if row["type"] == "attack"]
        handlers = [row for row in server if row["type"] == "attack_begin" and row["player"] == player]
        if sends and [row["target"] for row in sends] == [row["target"] for row in handlers]:
            offsets = [handler["ms"] - send["ms"] for send, handler in zip(sends, handlers)]
            yield f"{label} attack tap to server handler (wall ms, matched by order): {offsets}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("server", type=Path)
    parser.add_argument("clients", type=Path, nargs=2, metavar="CLIENT")
    parser.add_argument("--after", nargs=3, type=int, metavar=("SERVER_TICK", "A_TICK", "B_TICK"))
    parser.add_argument("--ticks", type=int, default=40)
    parser.add_argument("--floor-height", type=int, default=4)
    parser.add_argument("--terrain", type=Path, help="explicit platform geometry from diagnostics.terrain_lab")
    parser.add_argument("--targeting-yaw", choices=("head", "body"), default="head")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--block-source", choices=("key", "edge", "observed"), default="key")
    parser.add_argument("--client-model", choices=("mapped", "legacy"), default="mapped")
    parser.add_argument("--attack-source", choices=("wire", "edge"), default="wire")
    parser.add_argument("--packet-trajectories", action="store_true", help="replay passive client motion after each actual S12")
    parser.add_argument("--schedule", choices=("causal", "legacy"), default="causal")
    parser.add_argument("--timing", action="store_true", help="summarize capture timing without running the simulator")
    parser.add_argument("--events", action="store_true", help="print server phase order in every attack tick")
    args = parser.parse_args()
    try:
        terrain = None
        if args.terrain is not None:
            layout = json.loads(args.terrain.read_text())
            tiles = tuple(Platform(**p) for p in layout.pop("platforms"))
            blocks = tuple(BlockVolume(**b) for b in layout.pop("blocks", ()))
            terrain = Terrain(platforms=tiles, blocks=blocks, **layout)
        server = read_trace(args.server, 1, "shutdown")
        clients = tuple(read_trace(path, 2, "manual") for path in args.clients)
        if args.timing:
            print("\n".join(timing_report(server, clients)))
            return
        if args.packet_trajectories:
            for label, rows in zip("AB", clients):
                for seq, samples in packet_trajectories(rows, args.floor_height, terrain=terrain):
                    if not samples:
                        print(f"{label} S12 seq {seq}: no passive samples")
                        continue
                    pos, motion, ground, predicted_ground = zip(*samples)
                    mismatches = sum(a != b for a, b in zip(ground, predicted_ground))
                    print(f"{label} S12 seq {seq}: n={len(samples)} max_pos={max(pos):.8g} "
                          f"max_motion={max(motion):.8g} ground_mismatches={mismatches}")
            return
        if args.after is None:
            for label, rows in zip(("server", "A", "B"), (server, *clients)):
                print(f"{label} landmarks (wall clock is a coarse alignment aid)")
                tick = None
                for row in rows:
                    if row["type"] in ("tick", "tick_begin"):
                        tick = row["tick"]
                    if row["type"] in ("attack_begin", "attack", "hurt"):
                        print(f'  tick {tick} seq {row["seq"]} ms {row["ms"]} {row["type"]}')
            return
        if args.ticks < 1:
            raise ValueError("--ticks must be positive")
        metrics, ordering, compared = replay(server, clients, args.after, args.ticks, args.floor_height, args.seed, args.block_source, args.schedule, args.attack_source, args.client_model == "mapped",
                                             targeting_yaw=TargetingYaw(args.targeting_yaw), terrain=terrain)
    except (KeyError, ValueError, OSError) as error:
        parser.error(str(error))
    print(f"Anchors server/A/B {tuple(args.after)}  |  seed {args.seed}  |  schedule {args.schedule}  |  client model {args.client_model}  |  block source {args.block_source}  |  attack source {args.attack_source}  |  open-loop ticks {compared}/{args.ticks}")
    for line in metrics.report():
        print(line)
    if args.events:
        for tick, phases in ordering:
            print(f"server tick {tick}: {' → '.join(phases)}")


if __name__ == "__main__":
    main()
