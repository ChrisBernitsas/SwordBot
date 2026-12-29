"""Replay recorded local input and server boundaries through the native combat kernels."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
import ctypes as c
import json
from math import dist
from pathlib import Path

from diagnostics.analyze_click_burst import load
from diagnostics.combat_live_v2 import click_trials, jump_trials
from physics.attack import AttackTick
from physics.block_hit_validation import compare
from physics.damage import HitKind, MeleeAttacker, attack_damage, resolve_melee_attempt
from physics.item_use import ItemUseTick
from physics.knockback import add_sprint_knockback, encode_velocity_packet, melee_knockback
from physics.native_event_wave import Command, Damage, Int, Motion, Server, Vec, validate_library
from physics.targeting import PickKind
from physics.validate_duel import by_id, damage_state, iter_trace, read_trace, weapon


class Click(c.Structure):
    _fields_ = [("miss", Int), ("swings", Int), ("attacks", Int)]


class Use(c.Structure):
    _fields_ = [("blocking", Int), ("delay", Int), ("starts", Int), ("released", Int)]


class Hit(c.Structure):
    _fields_ = [("incoming", c.c_double), ("applied", c.c_double), ("kind", Int), ("critical", Int), ("sprint", Int)]


class Probes:
    def __init__(self, library):
        lib = self.lib = validate_library(library)
        lib.swordbot_replay_click.argtypes = (Int,) * 5
        lib.swordbot_replay_click.restype = Click
        lib.swordbot_replay_use.argtypes = (Int,) * 6
        lib.swordbot_replay_use.restype = Use
        lib.swordbot_replay_travel.argtypes = c.POINTER(Motion), c.POINTER(Command), c.c_double, c.c_double
        lib.swordbot_replay_travel.restype = None
        lib.swordbot_replay_melee.argtypes = (c.POINTER(Server), c.POINTER(Server), c.c_double, c.c_int, c.POINTER(Damage),
                                            c.POINTER(Vec), c.POINTER(Hit))
        lib.swordbot_replay_melee.restype = None

    def dispatch(self, miss, mouse_over, *, queued_presses, held, using_item=False):
        pick = (PickKind.MISS, PickKind.BLOCK, PickKind.ENTITY).index(mouse_over.kind)
        row = self.lib.swordbot_replay_click(miss, pick, queued_presses, held, using_item)
        return AttackTick(row.miss, (mouse_over.target_id,) * row.attacks, row.swings)

    def use(self, button, delay, *, active, same_slot, sword):
        row = self.lib.swordbot_replay_use(delay, active, same_slot, sword, button.presses, button.held)
        return ItemUseTick(bool(row.blocking), row.delay, row.starts, bool(row.released))

    def travel(self, state, controls, world, *, yaw, using_item=False):
        m = Motion.from_movement(state)
        command = Command.input(controls, yaw, using_item=using_item)
        self.lib.swordbot_replay_travel(c.byref(m), c.byref(command), world.height, world.slipperiness)
        return m.movement()

    def melee(self, a, b, attribute, *, pvp=True):
        def server(row):
            return Server(Vec(*row["pos"]), Vec(*row["motion"]), row["yaw"], row["pitch"], row["fall"],
                          row["ground"], row["sprinting"], False)

        source, target = server(a), server(b)
        d = Damage(b["health"], 20, b["last_damage"], b["resistance"], b["max_resistance"],
                   b["hurt"], b["armor"], b["blocking"])
        vector, hit = Vec(), Hit()
        self.lib.swordbot_replay_melee(c.byref(source), c.byref(target), attribute, pvp, c.byref(d),
                                      c.byref(vector), c.byref(hit))
        return hit, d, tuple(vector)


def damage_windows(rows):
    context = None
    attributes = {}
    phase = None
    for row in rows:
        kind = row["type"]
        if kind == "living_begin":
            player = row["player"]
            attributes[player] = attack_damage(weapon(by_id(row)[player]["item"]))
        if kind in ("round_ready", "round_start", "round_end", "round_stop"):
            phase = row
        if kind == "attack_begin":
            if context is not None:
                raise ValueError("nested attack window")
            context = row, None, None, None
        elif context is not None:
            begin, damage, accepted, wire = context
            source, target = begin["player"], begin["target"]
            if kind == "damage_begin" and row["player"] == target and row["attacker"] == source:
                damage = row
            elif kind == "damage_end" and row["player"] == target and row["attacker"] == source:
                accepted = row["accepted"]
            elif kind == "velocity_send" and row["player"] == row["target"] == target:
                wire = tuple(row["raw"])
            elif kind == "attack_end":
                if (row["player"], row["target"]) != (source, target):
                    raise ValueError("mismatched attack window")
                context = None
                if damage is not None:
                    before = by_id(damage)
                    a, b = before[source], before[target]
                    attribute = attributes.get(source, attack_damage(weapon(a["item"])))
                    yield a, b, attribute, damage["incoming"], accepted, wire, by_id(row)[target], phase, damage["seq"]
                continue
            context = begin, damage, accepted, wire
    if context is not None:
        raise ValueError("incomplete attack window")


def compare_damage(rows, probes, *, managed_pvp=False):
    stats = Counter()
    mismatches = []
    excluded = []
    for a, b, attribute, incoming, accepted, wire, after, phase, seq in damage_windows(rows):
        attacker = MeleeAttacker(weapon(a["item"]), a["sprinting"], a["fall"], a["ground"], attack_attribute=attribute)
        target = damage_state(b)
        nominal = resolve_melee_attempt(attacker, target)
        marker = None if phase is None else phase["type"]
        pvp = not (managed_pvp and marker in ("round_ready", "round_end"))
        if not pvp:
            stats["managed_pvp_disabled_attempts"] += 1
            if nominal.accepted:
                excluded.append(dict(seq=seq, round=phase["round_id"], phase=marker,
                                     round_marker_seq=phase["seq"], nominal_hp=nominal.applied_damage))
        py = nominal if pvp else resolve_melee_attempt(attacker, target, valid_target=False)
        hit, native, vector = probes.melee(a, b, attribute, pvp=pvp)
        kind = tuple(HitKind)[hit.kind]
        if (kind, hit.incoming, hit.applied, bool(hit.critical), bool(hit.sprint)) != (
                py.kind, py.incoming_damage, py.applied_damage, py.critical_eligible, py.sprint_bonus):
            raise AssertionError("native melee classification or damage differs from Python")
        if native.health != py.target.health or native.resistance != py.target.hurt_resistant_time:
            raise AssertionError("native damage state differs from Python")
        motion = tuple(b["motion"])
        if py.sends_velocity:
            model = encode_velocity_packet(melee_knockback(a["pos"], b["pos"], motion, attacker_yaw=a["yaw"],
                                                            sprinting=py.sprint_bonus, overlap_direction=(1, 0)))
        else:
            model = add_sprint_knockback(motion, a["yaw"]) if py.sprint_bonus else motion
            motion = model
        if vector != model:
            raise AssertionError("native knockback differs from Python")
        stats[kind.value] += 1
        stats["critical_eligible"] += hit.critical
        stats["sprint_accepted"] += hit.sprint
        if (kind != HitKind.REJECTED) != accepted:
            stats["acceptance_mismatches"] += 1
            mismatches.append(dict(seq=seq, phase=marker))
        else:
            stats["acceptance_mismatches"] += 0
        stats["max_incoming_error_hp"] = max(stats["max_incoming_error_hp"], abs(nominal.incoming_damage - incoming))
        stats["max_health_error_hp"] = max(stats["max_health_error_hp"], abs(after["health"] - native.health))
        stats["resistance_mismatches"] += after["resistance"] != native.resistance
        stats["max_retained_motion_error"] = max(stats["max_retained_motion_error"], dist(after["motion"], motion))
        stats["wire_presence_mismatches"] += (wire is not None) != py.sends_velocity
        if wire is not None and py.sends_velocity:
            overlap = sum((b["pos"][i] - a["pos"][i])**2 for i in (0, 2)) < 1e-4
            stats["wire_overlap_y_only" if overlap else "wire_vectors"] += 1
            error = abs(wire[1] - vector[1]) if overlap else max(abs(a-b) for a, b in zip(wire, vector, strict=True))
            stats["max_wire_error"] = max(stats["max_wire_error"], error)
    return dict(stats, acceptance_mismatch_rows=mismatches, managed_pvp_prevented=excluded)


def cadence_capture(folder, probes, server):
    client, _, attacks, _ = load(folder)
    with (folder / "stimulus.jsonl").open() as stream:
        config, *markers = map(json.loads, stream)
    trials = defaultdict(dict)
    for row in markers:
        trials[row["trial"]].update(row)
    clicks = list(click_trials(client, trials.values(), attacks, dispatch=probes.dispatch))
    if clicks != list(click_trials(client, trials.values(), attacks)):
        raise AssertionError("native click dispatch differs from Python in recorded windows")
    jumps = list(jump_trials(client, config, trials.values(), server, travel=probes.travel))
    references = list(jump_trials(client, config, trials.values(), server))
    if len(jumps) != len(references):
        raise AssertionError("native jump probe count differs from Python")
    for a, b in zip(jumps, references, strict=True):
        if a != b:
            raise AssertionError("native movement differs from Python in recorded jump windows")
    samples = [sample for row in jumps for sample in row["velocity"] if "position_error" in sample]
    return dict(cadence_cases=len(clicks), scored_client_ticks=sum(
                    max(r["ticks"]) - min(r["ticks"]) + 1 for r in clicks if r["ticks"]),
                dispatch_mismatches=sum(len(r["tick_mismatches"]) for r in clicks),
                jump_windows=len(samples), max_jump_position_error=max((r["position_error"] for r in samples), default=0),
                max_jump_velocity_error=max((r["velocity_error"] for r in samples), default=0))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("library", type=Path)
    parser.add_argument("captures", nargs="+", type=Path)
    parser.add_argument("--block-control", type=Path)
    parser.add_argument("--managed-pvp", action="append", default=[], type=Path,
                        help="use managed-round markers as the server PvP gate for these captures")
    args = parser.parse_args()
    probes = Probes(args.library)
    for folder in args.captures:
        managed = folder.resolve() in {p.resolve() for p in args.managed_pvp}
        if (folder / "stimulus.jsonl").exists():
            server = read_trace(folder / "server.jsonl", 1, "shutdown")
            result = compare_damage(server, probes, managed_pvp=managed) | cadence_capture(folder, probes, server)
        else:
            result = compare_damage(iter_trace(folder / "server.jsonl", 1, "shutdown"), probes, managed_pvp=managed)
        print(folder.name, json.dumps(result, sort_keys=True))
    if args.block_control:
        block = args.block_control
        rows = (read_trace(block / "oneclient.jsonl", 2, "manual"),
                read_trace(block / "lunar-main.jsonl", 2, "manual"),
                read_trace(block / "server.jsonl", 1, "shutdown"))
        native = compare(*rows, dispatch=probes.dispatch, use_input=probes.use)
        if native != compare(*rows):
            raise AssertionError("native item-use and click predictions differ from Python")
        print(block.name, next(line for line in native if line.startswith("Differences over")))


if __name__ == "__main__":
    main()
