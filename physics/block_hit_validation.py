"""Compare a manual block-hit capture on the actual client and server tick boundaries."""

from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
from statistics import median

from physics.attack import step_attack_input
from physics.item_use import RightClick, step_item_use
from physics.targeting import MouseOver, PickKind
from physics.validate_duel import Metrics, by_id, inspect_attacks, read_trace

WIRE = {"attack": "C02", "swing_send": "C0A", "use_send": "C08", "release_send": "C07"}
HANDLER = {"attack": "attack_begin", "use_send": "use_begin", "release_send": "release_begin"}


def complete_ticks(rows):
    start, wires, edges = None, [], []
    for row in rows:
        kind = row["type"]
        if kind == "tick_start":
            start, wires, edges = row, [], []
        elif kind == "tick" and start is not None and start["tick"] == row["tick"]:
            yield start, row, wires, edges
            start = None
        elif start is not None and kind in WIRE:
            wires.append(row)
        elif start is not None and kind == "input":
            edges.append(row)


def compare(attacker_rows, target_rows, server, *, dispatch=step_attack_input, use_input=step_item_use):
    attacker, target = attacker_rows[0]["me"], target_rows[0]["me"]
    packets = {}
    lines = []
    for wire, handler in HANDLER.items():
        outgoing = [r for r in attacker_rows if r["type"] == wire]
        incoming = [r for r in server if r["type"] == handler and r["player"] == attacker]
        delays = []
        for sent, processed in zip(outgoing, incoming, strict=True):
            packets[sent["seq"]] = processed["tick"]
            delays.append(processed["ms"] - sent["ms"])
        if delays:
            lines.append(f"{WIRE[wire]} FIFO pairs {len(delays)}, wall delta min/median/max "
                         f"{min(delays)}/{median(delays):g}/{max(delays)} ms")
    before = [r for r in server if r["type"] == "damage_begin" and r["attacker"] == attacker]
    after = [r for r in server if r["type"] == "damage_end" and r["attacker"] == attacker]
    admitted = iter(zip(before, after, strict=True))
    health = {}
    # In this control every C02 reached the hit handler. Pair by ordinal, not
    # server tick, since a tick can handle more than one C02.
    attacks = (r for r in attacker_rows if r["type"] == "attack")
    for sent, (first, last) in zip(attacks, admitted, strict=True):
        if first["tick"] != packets[sent["seq"]] or first["player"] != target or last["player"] != target:
            raise ValueError("unexpected C02 handler alignment for this control")
        b, a = by_id(first)[target], by_id(last)[target]
        health[sent["seq"]] = b["health"], a["health"], last["accepted"]

    frame_delay = continuous_delay = local_miss = continuous_miss = 0
    continuous = False
    differences = Counter()
    scored = 0
    for start, end, wires, edges in complete_ticks(attacker_rows):
        n = start["tick"]
        if not start.get("aim"):
            continue
        aim = start["aim"]
        if not aim["focus"] or aim["gui"]:
            continuous = start["blocking"]
            frame_delay = continuous_delay = local_miss = continuous_miss = 0
            continue
        attack = sum(e["binding"] == "attack" and e["down"] for e in edges)
        use = sum(e["binding"] == "use" and e["down"] for e in edges)
        release = any(e["binding"] == "use" and not e["down"] for e in edges)
        cache = aim["cached"]
        pick = MouseOver(PickKind(cache["kind"].lower()), target_id=cache.get("id"))
        right = RightClick(use, end["keys"]["use"])
        exact = use_input(right, frame_delay, active=start["blocking"], same_slot=True, sword=True)
        held = end["keys"]["attack"]
        click = dispatch(local_miss, pick, queued_presses=attack, held=held, using_item=start["blocking"])
        model = use_input(right, continuous_delay, active=continuous, same_slot=True, sword=True)
        model_click = dispatch(continuous_miss, pick, queued_presses=attack, held=held, using_item=continuous)
        frame_delay, continuous_delay, continuous = exact.delay, model.delay, model.blocking
        local_miss, continuous_miss = click.miss_counter, model_click.miss_counter
        observed = [WIRE[e["type"]] for e in wires]

        def order(item, attack_tick):
            return (["C07"] * item.released + ["C0A", "C02"] * len(attack_tick.attempts)
                    + ["C0A"] * (attack_tick.swing_calls - len(attack_tick.attempts)) + ["C08"] * item.starts)

        expected, autonomous = order(exact, click), order(model, model_click)
        scored += 1
        if expected != observed:
            differences["at observed use-state boundary"] += 1
        if autonomous != observed:
            differences["without inventory/use corrections"] += 1
        if continuous != end["me"]["blocking"]:
            differences["end-of-tick local block state"] += 1
        if not (attack or expected != observed or autonomous != observed or continuous != end["me"]["blocking"]):
            continue
        handlers = " ".join(f'{WIRE[e["type"]]}@{packets[e["seq"]]}' for e in wires if e["seq"] in packets)
        result = " ".join(f'{b:g}→{a:g}HP {"accepted" if ok else "rejected"}'
                          for e in wires if e["type"] == "attack" for b, a, ok in (health[e["seq"]],))
        lines.append(f'{n} pick={cache["kind"]} block={int(start["blocking"])}→{int(end["me"]["blocking"])} '
                     f'A+={attack} U+={use} U-={int(release)} held={int(right.held)} '
                     f'actual={",".join(observed) or "-"} predicted={",".join(expected) or "-"} '
                     f'continuous={",".join(autonomous) or "-"} {handlers} {result}'.rstrip())
    lines.append(f"Differences over {scored} focused complete ticks {dict(differences)}")
    metrics = Metrics()
    inspect_attacks(server, metrics)
    return lines + metrics.report()


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    path = args.directory
    server = read_trace(path / "server.jsonl", 1, "shutdown")
    attacker = read_trace(path / "oneclient.jsonl", 2, "manual")
    target = read_trace(path / "lunar-main.jsonl", 2, "manual")
    print("\n".join(compare(attacker, target, server)))


if __name__ == "__main__":
    main()
