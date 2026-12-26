"""Compare loopback capture timing with an independently configured local simulation."""

import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
from math import ceil
from pathlib import Path
from statistics import median

from physics.duel import AttackIntent, Duel, DuelAction, DuelConfig, OpponentView, PlayerSetup, VelocityUpdate
from physics.movement import ClientMovement
from physics.scheduler import DuelScheduler, PlayerMovementPacket, Stage
from physics.timing import ClientFrameClock, LinkTiming, MS_NS, TickClock
from physics.tracking import RemotePose
from physics.trace_timing import packet_pairs, signature
from physics.validate_duel import read_trace


def distribution(values):
    if not values:
        return "no complete samples"
    ordered = sorted(values)
    return (f"n={len(ordered)} min={ordered[0]:g} median={median(ordered):g} "
            f"p95={ordered[ceil(len(ordered) * .95) - 1]:g} max={ordered[-1]:g}")


def interval_summary(times):
    gaps = [(b - a) / MS_NS for a, b in zip(times, times[1:])]
    return (f"{distribution(gaps)} <1ms={sum(x < 1 for x in gaps)} "
            f">75ms={sum(x > 75 for x in gaps)}")


def report_counts(counts):
    total = sum(counts.values())
    if not total:
        return "no server ticks"
    return " ".join(f"{k}={v / total:.1%}" for k, v in sorted(counts.items()))


def analyze_capture(server, clients):
    start = max(rows[0]["ms"] for rows in clients)
    end = min(rows[-1]["ms"] for rows in clients)
    ticks = {r["tick"] for r in server if r["type"] == "tick_begin" and start <= r["ms"] <= end}
    yield "server interval ms " + interval_summary([r["elapsed_ns"] for r in server
                                                   if r["type"] == "tick_begin" and r["tick"] in ticks])
    moves = Counter((row["tick"], row["player"]) for row in server if row["type"] == "move_begin")
    for label, client in zip("AB", clients):
        player = client[0]["me"]
        ends = [r for r in client if r["type"] == "tick"]
        end_sequences = [r["seq"] for r in ends]
        yield f"{label} client interval ms " + interval_summary([r["elapsed_ns"] for r in ends])
        yield f"{label} reports per server tick " + report_counts(Counter(moves[tick, player] for tick in ticks))
        tracked = {outbound: packet_pairs(client, server, outbound=outbound) or () for outbound in (True, False)
                   if client[0].get("timing")}
        for kind, outbound in (("move", True), ("attack", True), ("velocity", False)):
            if outbound in tracked:
                pairs = tracked[outbound]
            elif kind in ("attack", "velocity"):
                local = [r for r in client if r["type"] == kind and (outbound or r["id"] == player)]
                remote = [r for r in server if r["type"] == ("attack_begin" if outbound else "velocity_send")
                          and r["player"] == player and (outbound or r["target"] == player)]
                pairs = (tuple((kind, a, b) for a, b in zip(local, remote))
                         if [signature(kind, r) for r in local] == [signature(kind, r) for r in remote] else ())
            else:
                continue
            values = [(b["ms"] - a["ms"]) * (1 if outbound else -1) for k, a, b in pairs
                      if k == kind and (outbound or a["id"] == player)]
            direction = "tap→handler" if outbound else "send→tap"
            yield f"{label} {kind} {direction} wall ms " + distribution(values)
            if kind == "velocity":
                gaps = []
                for k, row, _ in pairs:
                    if k != kind or row["id"] != player:
                        continue
                    index = bisect_right(end_sequences, row["seq"])
                    if index < len(ends):
                        gaps.append((ends[index]["elapsed_ns"] - row["elapsed_ns"]) / MS_NS)
                yield f"{label} velocity tap→next END ms " + distribution(gaps)


def experiment(client_clocks, server_clock, links, ticks, seed, *, mapped_client=True):
    def setup(z, yaw):
        return PlayerSetup(ClientMovement((0, 4, z), (0, -0.0784, 0), True), yaw=yaw)

    duel = Duel(setup(0, 0), setup(2, 180), seed=seed, config=DuelConfig(max_ticks=ticks))
    scheduler = DuelScheduler(duel, client_clocks=client_clocks, server_clock=server_clock,
                              links=links, timing_seed=seed, mapped_client=mapped_client)

    def action(player, tick):
        return DuelAction(attack_presses=int(player == 0 and tick == 2))

    return [scheduler.step(action) for _ in range(ticks)]


def analyze_simulation(frames):
    groups = {PlayerMovementPacket: "move", AttackIntent: "attack",
              VelocityUpdate: "velocity", OpponentView: "opponent view", RemotePose: "opponent view"}
    yield "server interval ms " + interval_summary([frame.time_ns for frame in frames])
    completed = defaultdict(dict)
    waits = defaultdict(list)
    for frame in frames:
        for event in frame.packets:
            stages = completed[event.sequence]
            stages[event.stage] = event
            if event.stage not in (Stage.PROCESSED, Stage.APPLIED):
                continue
            generated, delivered = stages[Stage.GENERATED], stages[Stage.DELIVERED]
            assert generated.sampled_delay_ns is not None
            transport = delivered.time_ns - generated.time_ns
            queue = event.time_ns - delivered.time_ns
            kind = groups.get(type(event.packet.payload))
            if kind is not None:
                label = "AB"[event.packet.player]
                end_stage = "server queue" if event.packet.to_server else "client application"
                for metric, ns in (
                    ("sampled transport", generated.sampled_delay_ns),
                    ("FIFO wait", transport - generated.sampled_delay_ns),
                    (end_stage, queue),
                    ("generation→handler" if event.packet.to_server else "generation→delivery",
                     transport + (queue if event.packet.to_server else 0)),
                ):
                    waits[label, kind, metric].append(ns / MS_NS)
            del completed[event.sequence]
    for player, label in enumerate("AB"):
        times = [tick.time_ns for frame in frames for tick in frame.clients if tick.player == player]
        yield f"{label} client interval ms " + interval_summary(times)
        moves = Counter(sum(report.player == player for report in frame.server.reports) for frame in frames)
        yield f"{label} reports per server tick " + report_counts(moves)
        for (owner, kind, metric), samples in sorted(waits.items()):
            if owner == label:
                yield f"{label} {kind} {metric} ms " + distribution(samples)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", action="append", type=Path, metavar="DIRECTORY", default=[])
    parser.add_argument("--client-model", choices=("legacy", "mapped"), default="mapped")
    parser.add_argument("--ticks", type=int, default=4000)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--server-phase-ms", type=int, default=0)
    parser.add_argument("--server-jitter-ms", type=int, default=0)
    for flag, default in (
        ("client-phase", (0, 0)), ("frame", (16, 16)), ("frame-jitter", (0, 0)),
        ("stall", (0, 0)), ("outbound", (0, 0)), ("inbound", (0, 0)),
        ("outbound-jitter", (0, 0)), ("inbound-jitter", (0, 0)),
    ):
        parser.add_argument(f"--{flag}-ms", nargs=2, type=int, default=default, metavar=("A", "B"))
    parser.add_argument("--stall-probability", nargs=2, type=float, default=(0.0, 0.0), metavar=("A", "B"))
    args = parser.parse_args()
    try:
        if args.ticks < 1:
            raise ValueError("ticks must be positive")
        client_clocks = tuple(ClientFrameClock(TickClock(p * MS_NS, f * MS_NS, jitter_ns=j * MS_NS),
                                              s * MS_NS, chance)
                              for p, f, j, s, chance in zip(args.client_phase_ms, args.frame_ms, args.frame_jitter_ms,
                                                           args.stall_ms, args.stall_probability))
        server_clock = TickClock(args.server_phase_ms * MS_NS, jitter_ns=args.server_jitter_ms * MS_NS)
        links = tuple(LinkTiming(*(value * MS_NS for value in settings))
                      for settings in zip(args.outbound_ms, args.inbound_ms, args.outbound_jitter_ms,
                                          args.inbound_jitter_ms))
        for path in args.capture:
            server = read_trace(path / "server.jsonl", 1, "shutdown")
            clients = [read_trace(path / name, 2, "manual") for name in ("lunar-main.jsonl", "oneclient-alt.jsonl")]
            print(path)
            print("\n".join(analyze_capture(server, clients)))
        print(f"Simulation seed={args.seed} ticks={args.ticks} nominal RTT ms={[link.rtt_ns / MS_NS for link in links]}")
        frames = experiment(client_clocks, server_clock, links, args.ticks, args.seed,
                            mapped_client=args.client_model == "mapped")
        print("\n".join(analyze_simulation(frames)))
    except (KeyError, OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
