"""Compare the experimental C++ picker to Python in offline batches and replays."""

import argparse
from collections import Counter
from pathlib import Path
from random import Random
from statistics import median
from time import perf_counter
from unittest.mock import patch

from physics import duel, fidelity_check, observation_validation
from physics._math import float32
from physics.benchmark import _worker, report, run_match
from physics.geometry import Bounds, player_bounds
from physics.native_targeting import NativeTargeting, Query, Result, build
from physics.targeting import ClientTarget, ClientView, pick_player


def cases(count, seed):
    rng = Random(seed)
    for index in range(count):
        x, y, z = rng.uniform(-20, 20), rng.uniform(4, 6), rng.uniform(-20, 20)
        yaw, pitch = rng.uniform(-720, 720), rng.uniform(-90, 90)
        if index % 2:
            yaw, pitch = rng.choice((0., 90., 180., 270.)), rng.choice((0., 30., -30.))
            y = 4.
        floor = None if index % 7 == 0 else 4
        view = ClientView((x, y, z), yaw, pitch, rng.choice((1.62, 1.54)))
        feet = x + rng.uniform(-4, 4), y + rng.uniform(-1.8, 1.8), z + rng.uniform(-4, 4)
        target = None if index % 17 == 0 else ClientTarget(index, player_bounds(feet), index % 13 != 0)
        yield view, target, floor


def verify(actual, expected, label):
    if actual != expected:
        raise AssertionError(f"Targeting mismatch at {label!r}: {expected!r} versus {actual!r}")


def microbenchmark(native, count, repeat):
    samples = tuple(cases(count, 20261228))
    queries = (Query * count)(*(Query.from_view(*sample) for sample in samples))
    results = (Result * count)()
    expected = [pick_player(view, target, floor_height=floor) for view, target, floor in samples]
    native.run(queries, results)
    for index, (row, sample, reference) in enumerate(zip(results, samples, expected, strict=True)):
        verify(row.mouse_over(sample[1]), reference, index)
    print(f"{count} exact picks by kind: {dict(Counter(row.kind.value for row in expected))}")
    timings = {name: [] for name in ("python", "native_scalar", "native_prepacked", "native_with_marshal")}

    def marshaled():
        queries = (Query * count)(*(Query.from_view(*sample) for sample in samples))
        native.run(queries, results)
        return [row.mouse_over(sample[1]) for row, sample in zip(results, samples, strict=True)]

    variants = {
        "python": lambda: [pick_player(v, t, floor_height=f) for v, t, f in samples],
        "native_scalar": lambda: [native.pick(v, t, floor_height=f) for v, t, f in samples],
        "native_prepacked": lambda: native.run(queries, results),
        "native_with_marshal": marshaled,
    }
    for i in range(repeat):
        order = tuple(variants) if i % 2 == 0 else tuple(reversed(variants))
        for label in order:
            begin = perf_counter()
            variants[label]()
            timings[label].append(perf_counter() - begin)
    for label, seconds in timings.items():
        print(f"{label}: {count / median(seconds):,.0f} picks/s (median of {repeat})")


def replay(native, root):
    count = Counter()

    def checked(view, target, *, floor_height=None):
        direct = native.pick(view, target, floor_height=floor_height)
        reference = pick_player(view, target, floor_height=floor_height)
        verify(direct, reference, (view, target))
        count[reference.kind.value] += 1
        return direct

    # Use both existing free runs and the tracked-position targeting
    # comparisons driven by recorded remote packet receipts.
    with patch.object(duel, "pick_player", checked), patch.object(observation_validation, "pick_player", checked):
        fidelity_check.suite(root / "duel.wz4A5P1Z", fidelity_check.FIRST,
                             block_source="key", attack_source="wire", compare_body=True)
        fidelity_check.suite(root / "duel.YPgQMlFD", fidelity_check.FOLLOWUP,
                             block_source="edge", attack_source="edge", compare_body=True)
        directory = root / "duel.ooCy7Gxy"
        server = observation_validation.read_trace(directory / "server.jsonl", 1, "shutdown")
        for name in ("lunar-main", "oneclient-alt"):
            client = observation_validation.read_trace(directory / f"{name}.jsonl", 2, "manual")
            observation_validation.measure(client, server)
    print(f"Exact recorded-replay picks: {sum(count.values())}, by kind: {dict(count)}")
    boundary = root / "duel.eTnbP8fR" / "oneclient-alt.jsonl"
    callbacks = [r for r in observation_validation.read_trace(boundary, 2, "manual")
                 if r["type"] == "input" and r["binding"] == "attack" and r["down"]]
    if len(callbacks) != 10:
        raise AssertionError("Expected all ten boundary-session callbacks")
    for row in callbacks:
        aim = row["aim"]
        x, y, z = aim["eye"]
        view = ClientView((x, y - float32(1.62), z), aim["yaw"], aim["pitch"])
        player, = aim["players"]
        target = ClientTarget(player["id"], Bounds(*(tuple(p) for p in player["box"])), player["pickable"])
        pick = checked(view, target, floor_height=4)
        expected = aim["cached"]
        verify((pick.kind.name, pick.target_id), (expected["kind"], expected.get("id")), row["tick"])
    print("10/10 recorded stationary boundary and staging cache outcomes matched")



def simulator(native, fights, repeat):
    variant = dict(mirrored_phases=True, targeting_yaw=duel.TargetingYaw.BODY)
    reference = [run_match(i, 19, 360, "latency", **variant) for i in range(fights)]
    for i in range(repeat):
        order = (("python", pick_player), ("native", native.pick))
        for name, picker in (order if i % 2 == 0 else order[::-1]):
            with patch.object(duel, "pick_player", picker):
                results = _worker(range(fights), 19, 360, "latency", None, variant)
            verify(results.matches, reference, name)
            print(name, end=" ")
            report([results], detailed=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", type=Path, required=True)
    parser.add_argument("--build", action="store_true")
    parser.add_argument("--recordings", type=Path)
    parser.add_argument("--count", type=int, default=32768)
    parser.add_argument("--fights", type=int, default=80)
    parser.add_argument("--repeat", type=int, default=3)
    args = parser.parse_args()
    if min(args.count, args.fights, args.repeat) < 1:
        parser.error("positive fixture counts and repeat required")
    if args.build:
        build(args.library)
    native = NativeTargeting(args.library)
    microbenchmark(native, args.count, args.repeat)
    simulator(native, args.fights, args.repeat)
    if args.recordings:
        replay(native, args.recordings)


if __name__ == "__main__":
    main()
