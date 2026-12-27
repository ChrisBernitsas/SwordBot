"""Analyze actual input polls, cached picks, wire sends, and localhost damage handlers."""

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass, field
import json
from pathlib import Path

from physics.trace_timing import packet_pairs
from physics.validate_duel import by_id, read_trace


def attack_down(row):
    return row["type"] == "input" and row["binding"] == "attack" and row["down"]


@dataclass
class ClientTick:
    start: dict
    end: dict | None = None
    wire: list = field(default_factory=list)


def index_ticks(rows):
    ticks = {}
    current = None
    for row in rows:
        if row["type"] == "tick_start":
            current = ticks[row["tick"]] = ClientTick(row)
        elif row["type"] == "tick":
            if current is not None and current.start["tick"] == row["tick"]:
                current.end = row
            current = None
        elif current is not None and row["type"] in ("swing_send", "attack"):
            current.wire.append(row)
    return ticks


def attack_outcomes(server):
    pending = None
    result = {}
    for row in server:
        kind = row["type"]
        if kind == "attack_begin":
            pending = row
            damage = None
            incoming = None
        elif pending is not None and kind == "damage_begin" and (row["player"], row["attacker"]) == (
                pending["target"], pending["player"]):
            incoming = row["incoming"]
        elif pending is not None and kind == "damage_end" and (row["player"], row["attacker"]) == (
                pending["target"], pending["player"]):
            damage = row["accepted"]
        elif pending is not None and kind == "attack_end":
            if (row["player"], row["target"]) != (pending["player"], pending["target"]):
                raise ValueError("Mismatched attack handler markers")
            before = by_id(pending).get(row["target"])
            after = by_id(row).get(row["target"])
            if damage is True:
                classification = "accepted"
            elif (damage is False and before and before["health"] > 0 and incoming is not None
                  and before["resistance"] > before["max_resistance"] / 2 and incoming <= before["last_damage"]):
                classification = "hurt-resistance rejection"
            elif damage is False:
                classification = "damage rejected"
            else:
                classification = "handler without damage call"
            result[pending["seq"]] = dict(tick=row["tick"], target=row["target"], outcome=classification,
                                            health_drop=None if not before or not after else before["health"]-after["health"])
            pending = None
    if pending is not None:
        raise ValueError("Unclosed attack handler")
    return result


def timing_class(downs, ticks):
    if len(downs) != 2:
        return f"{len(downs)} down edges"
    for row in downs:
        tick = ticks.get(row["tick"])
        if not tick or not tick.end or not tick.start["seq"] < row["seq"] < tick.end["seq"]:
            return "incomplete tick markers"
    delta = downs[1]["tick"] - downs[0]["tick"]
    return ("same tick" if delta == 0 else "consecutive ticks" if delta == 1 else "separate ticks")


def load(run_dir):
    server = read_trace(run_dir / "server.jsonl", 1, "shutdown")
    oneclient = read_trace(run_dir / "oneclient-alt.jsonl", 2, "manual")
    lunar = read_trace(run_dir / "lunar-main.jsonl", 2, "manual")
    if oneclient[0]["me"] == lunar[0]["me"]:
        raise ValueError("Recordings are from the same player")
    pairs = packet_pairs(oneclient, server, outbound=True)
    if pairs is None:
        raise ValueError("No unique OneClient-to-server FIFO packet alignment")
    outcomes = attack_outcomes(server)
    return oneclient, lunar, {local["seq"]: outcomes[remote["seq"]] for kind, local, remote in pairs if kind == "attack"}


def report_trial(metadata, edges, ticks, server_attacks):
    downs = [row for row in edges if attack_down(row)]
    kind = timing_class(downs, ticks)
    wires = [row for tick in dict.fromkeys(row["tick"] for row in downs) if tick in ticks for row in ticks[tick].wire]
    swings = sum(row["type"] == "swing_send" for row in wires)
    attacks = [server_attacks[row["seq"]] for row in wires if row["type"] == "attack"]
    samples = [row.get("aim", {}) for row in downs]
    caches = [(aim.get("cached") or {}).get("kind") for aim in samples]
    ids = [(aim.get("cached") or {}).get("id") for aim in samples]
    device_ns = [row.get("device_event_ns") for row in downs]
    device_gap = (device_ns[1] - device_ns[0]) / 1e6 if len(device_ns) == 2 and None not in device_ns else None
    print(json.dumps(dict(trial=metadata["trial"], target_mode="off" if metadata["yaw"] else "on",
                          nominal_ms=metadata["gap_ms"], posted_ms=metadata.get("posted_gap_ms"), device_ms=device_gap,
                          client_ticks=[row["tick"] for row in downs], timing=kind,
                          edge_order=["down" if row["down"] else "up" for row in edges], caches=caches, cached_ids=ids,
                          focused=[aim.get("focus") for aim in samples],
                          callback_devices=[row.get("device") for row in downs],
                          click_wire_order=["C0A" if row["type"] == "swing_send" else "C02" for row in wires],
                          swings=swings, attacks=attacks)))
    return kind, tuple(caches), swings, tuple(attack["outcome"] for attack in attacks)


def automated(run_dir):
    oneclient, lunar, attacks = load(run_dir)
    with (run_dir / "stimulus.jsonl").open() as stream:
        manifest = [json.loads(line) for line in stream]
    config, *records = manifest
    if (config["attacker"], config["target"]) != (oneclient[0]["me"], lunar[0]["me"]):
        raise ValueError("Stimulus manifest does not match capture players")
    trials = defaultdict(dict)
    for row in records:
        trials[row["trial"]].update(row)
    ticks = index_ticks(oneclient)
    edges = [row for row in oneclient if row["type"] == "input" and row["binding"] == "attack"]
    claimed = set()
    totals = Counter()
    for trial in trials.values():
        if "end_ms" not in trial:
            print(f"Trial {trial['trial']} lacks a stimulus end marker. Preserve it as incomplete.")
            continue
        selected = [row for row in edges if trial["start_ms"] <= row["ms"] <= trial["end_ms"]]
        claimed.update(row["seq"] for row in selected)
        totals[("off" if trial["yaw"] else "on", *report_trial(trial, selected, ticks, attacks))] += 1
    for group, count in totals.items():
        print(count, group)
    extras = [(row["seq"], row["tick"], row["down"]) for row in edges if row["seq"] not in claimed]
    print(f"Unassigned attack edges (sequence, tick, down): {extras}")


def manual(run_dir):
    oneclient, _, attacks = load(run_dir)
    ticks = index_ticks(oneclient)
    counts = Counter()
    for row in oneclient:
        if not attack_down(row):
            continue
        tick = ticks[row["tick"]]
        cache = (row.get("aim", {}).get("cached") or {}).get("kind")
        focus = (tick.start.get("aim", {}).get("focus"), row.get("aim", {}).get("focus"))
        wire = [r for r in tick.wire if r["type"] == "attack"]
        swings = sum(r["type"] == "swing_send" for r in tick.wire)
        counts[(cache, focus, swings, tuple(attacks[r["seq"]]["outcome"] for r in wire))] += 1
    for group, count in counts.items():
        print(count, group)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--manual", action="store_true", help="summarize cache, focus, wire and outcome per click")
    args = parser.parse_args()
    try:
        (manual if args.manual else automated)(args.capture)
    except (KeyError, OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
