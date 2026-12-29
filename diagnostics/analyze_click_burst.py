"""Analyze actual input polls, cached picks, wire sends, and localhost damage handlers."""

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass, field
import json
import math
from pathlib import Path

from diagnostics.experiments import plan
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
            # The Netty tap may log a queued output after END and before the next START.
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
    if len(downs) not in (2, 3):
        return f"{len(downs)} down edges"
    for row in downs:
        tick = ticks.get(row["tick"])
        if not tick or not tick.end or not tick.start["seq"] < row["seq"] < tick.end["seq"]:
            return "incomplete tick markers"
    delta = downs[-1]["tick"] - downs[0]["tick"]
    if len(downs) == 3 and delta and len({d["tick"] for d in downs}) < 3:
        return "mixed ticks"
    if len(downs) == 3 and delta == 2:
        return "consecutive ticks"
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
    return oneclient, lunar, {local["seq"]: outcomes[remote["seq"]] for kind, local, remote in pairs if kind == "attack"}, pairs


def report_trial(metadata, edges, ticks, server_attacks, wires=None):
    downs = [row for row in edges if attack_down(row)]
    kind = timing_class(downs, ticks)
    if wires is None:
        wires = [row for tick in dict.fromkeys(row["tick"] for row in downs) if tick in ticks for row in ticks[tick].wire]
    swings = sum(row["type"] == "swing_send" for row in wires)
    attacks = [server_attacks[row["seq"]] for row in wires if row["type"] == "attack"]
    samples = [row.get("aim", {}) for row in downs]
    caches = [(aim.get("cached") or {}).get("kind") for aim in samples]
    ids = [(aim.get("cached") or {}).get("id") for aim in samples]
    device_ns = [row.get("device_event_ns") for row in downs]
    device_gap = None
    if len(device_ns) in (2, 3) and None not in device_ns:
        gaps = [(b - a) / 1e6 for a, b in zip(device_ns, device_ns[1:])]
        device_gap = gaps[0] if len(gaps) == 1 else gaps
    print(json.dumps(dict(trial=metadata["trial"], experiment=metadata.get("experiment", "click-burst"),
                          route=metadata.get("route"),
                          target_mode="off" if metadata.get("pick", "MISS" if metadata["yaw"] else "ENTITY") == "MISS" else "on",
                          nominal_ms=metadata["gap_ms"], posted_ms=metadata.get("posted_gap_ms"), device_ms=device_gap,
                          client_ticks=[row["tick"] for row in downs], timing=kind,
                          edge_order=["down" if row["down"] else "up" for row in edges], caches=caches, cached_ids=ids,
                          focused=[aim.get("focus") for aim in samples],
                          callback_devices=[row.get("device") for row in downs],
                          click_wire_order=["C0A" if row["type"] == "swing_send" else "C02" for row in wires],
                          swings=swings, attacks=attacks)))
    return kind, tuple(caches), swings, tuple(attack["outcome"] for attack in attacks)


def report_movement(trial, oneclient, pairs):
    before, after = trial["start_ms"], trial["end_ms"]
    initial = next((row for row in reversed(oneclient) if row["type"] == "tick" and row["ms"] < before), None)
    ticks = [row for row in oneclient if row["type"] == "tick" and before <= row["ms"] <= after]
    movement = [remote for kind, local, remote in pairs if kind == "move" and before <= local["ms"] <= after]
    direction = (-math.sin(math.radians(trial["yaw"])), math.cos(math.radians(trial["yaw"])))

    def forward(position):
        if initial is None:
            return 0.0
        x, _, z = initial["me"]["pos"]
        return direction[0] * (position[0] - x) + direction[1] * (position[2] - z)

    local = forward(ticks[-1]["me"]["pos"]) if ticks else 0.0
    remote = forward(by_id(movement[-1])[oneclient[0]["me"]]["pos"]) if movement else 0.0
    held = sum(row["keys"]["w"] for row in ticks)
    print(json.dumps(dict(trial=trial["trial"], experiment="movement", forward_ticks=held,
                          sprint_ticks=sum(row["me"]["sprinting"] for row in ticks),
                          client_forward_blocks=local, server_forward_blocks=remote)))
    return held > 0 and local > .1 and remote > .1


def automated(run_dir):
    oneclient, lunar, attacks, pairs = load(run_dir)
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
    wire = [row for row in oneclient if row["type"] in ("swing_send", "attack")]
    claimed = set()
    totals = Counter()
    failures = []
    coverage = set()
    triple_coverage = set()
    missing_edges = set()
    valid_edges = set()
    for trial in trials.values():
        number = trial["trial"]
        case = trial.get("case", number)
        experiment = trial.get("experiment", "click-burst")
        action = trial.get("action", "pair")
        if "setup_error" in trial:
            missing_edges.add(case)
            print(f"Trial {number} setup failure: {trial['setup_error']}")
            continue
        if "end_ms" not in trial:
            failures.append(f"Trial {number} lacks a stimulus end marker")
            continue
        selected = [row for row in edges if trial["start_ms"] <= row["ms"] <= trial["end_ms"]]
        claimed.update(row["seq"] for row in selected)
        if action in ("jump-probe", "quiet", "cadence", "cadence-unlimited"):
            if trial.get("captured"):
                valid_edges.add(case)
            else:
                missing_edges.add(case)
            continue
        if action == "walk":
            if selected or not report_movement(trial, oneclient, pairs):
                missing_edges.add(case)
            else:
                valid_edges.add(case)
            continue
        expected = trial.get("pick", "MISS" if trial["yaw"] else "ENTITY")
        sends = [row for row in wire if trial["start_ms"] <= row["ms"] <= trial["end_ms"]]
        timing, caches, swings, dispositions = report_trial(trial, selected, ticks, attacks, sends)
        totals[(experiment, expected, timing, caches, swings, dispositions)] += 1
        count = {"tap": 1, "pair": 2, "triple": 3}[action]
        if ([row["down"] for row in selected] != [True, False] * count
                or any(row.get("device") != "mouse" for row in selected)):
            missing_edges.add(case)
            continue
        valid_edges.add(case)
        if experiment == "targeting":
            if (caches != (expected,) or swings != 1 or dispositions != (("accepted",) if expected == "ENTITY" else ())):
                failures.append(f"Trial {number} did not match the targeting control")
        elif experiment == "combat":
            if dispositions != ("accepted", "hurt-resistance rejection"):
                failures.append(f"Trial {number} did not show both expected damage outcomes")
        elif experiment == "click-triple" and timing == "same tick":
            expected_outcomes = ("accepted", "hurt-resistance rejection", "hurt-resistance rejection") if expected == "ENTITY" else ()
            if caches == (expected,) * 3 and swings == (3 if expected == "ENTITY" else 1) and dispositions == expected_outcomes:
                triple_coverage.add(expected)
            else:
                failures.append(f"Trial {number} did not match the same-tick triple control")
        elif experiment == "click-burst":
            if (caches == ("ENTITY", "ENTITY") and swings == 2
                    and dispositions == ("accepted", "hurt-resistance rejection")):
                coverage.add(("ENTITY", timing))
            if caches == ("MISS", "MISS") and not dispositions and (timing != "same tick" or swings == 1):
                coverage.add(("MISS", timing))
    for group, count in totals.items():
        print(count, group)
    extras = [(row["seq"], row["tick"], row["down"]) for row in edges if row["seq"] not in claimed]
    print(f"Unassigned attack edges (sequence, tick, down): {extras}")
    if "experiments" in config:
        planned = len(tuple(plan(config["experiments"], config["repeats"], config["seed"])))
        observed = {trial.get("case", trial["trial"]) for trial in trials.values() if "end_ms" in trial}
        if observed != set(range(1, planned + 1)):
            failures.append(f"Only {len(observed)}/{planned} planned cases have completed stimuli")
    if any(trial.get("experiment", "click-burst") == "click-burst" for trial in trials.values()):
        required = {(pick, timing) for pick in ("ENTITY", "MISS") for timing in ("same tick", "consecutive ticks")}
        print(f"Click-burst coverage: {sorted(coverage)}")
        if missing := required - coverage:
            failures.append(f"Missing click-burst controls: {sorted(missing)}")
    if "click-triple" in config.get("experiments", ()) and triple_coverage != {"ENTITY", "MISS"}:
        failures.append(f"Missing same-tick triple controls: {sorted({'ENTITY', 'MISS'} - triple_coverage)}")
    if extras:
        failures.append("Unassigned native attack edges")
    if unresolved := missing_edges - valid_edges:
        failures.append(f"No complete native edges for cases: {sorted(unresolved)}")
    if recovered := missing_edges & valid_edges:
        print(f"Cases recovered after missing native edges: {sorted(recovered)}")
    if failures:
        raise ValueError("; ".join(failures))


def manual(run_dir):
    oneclient, _, attacks, _ = load(run_dir)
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
