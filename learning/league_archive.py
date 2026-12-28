"""Immutable local league snapshots and a seeded historical opponent sampler."""

import hashlib
import json
from pathlib import Path


def archive_checkpoint(directory, source, *, label, update):
    """Preserve a checkpoint and publish its identity after an atomic write."""
    directory = Path(directory)
    source = Path(source)
    payload = source.read_bytes()
    digest = hashlib.sha256(payload).hexdigest()
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"{digest}.pt"
    if not target.exists():
        temp = target.with_suffix(".pending")
        temp.write_bytes(payload)
        temp.replace(target)
    elif hashlib.sha256(target.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Archive checkpoint hash mismatch at {target}")
    metadata = dict(label=label, update=update, sha256=digest, file=target.name, source=str(source))
    entry = directory / f"{digest}.json"
    if not entry.exists():
        temporary = entry.with_suffix(".pending")
        temporary.write_text(json.dumps(metadata, indent=2) + "\n")
        temporary.replace(entry)
    return metadata


def historical_weights(opponents, results):
    """Favor competitive opponents using smoothed, timeout-neutral match scores.

    Unrated entries receive the neutral prior. A uniform half-share keeps both old
    specialists and new snapshots available. Results come from a separate sparring
    bank, never the promotion holdout.
    """
    raw = {}
    for opponent in dict.fromkeys(opponents):
        wins, losses, timeouts = results.get(opponent, (0, 0, 0))
        if min(wins, losses, timeouts) < 0:
            raise ValueError("negative historical outcome count")
        win_rate = (wins + 8 + .5 * timeouts) / (wins + losses + timeouts + 16)
        raw[opponent] = 4 * win_rate * (1 - win_rate)
    if not raw:
        raise ValueError("historical pool is empty")
    total = sum(raw.values())
    return {name: .5 / len(raw) + .5 * weight / total for name, weight in raw.items()}


def sample_historical(rng, opponents, results):
    weights = historical_weights(opponents, results)
    return rng.choices(tuple(weights), tuple(weights.values()))[0]


def matrix_results(rows, focal, opponents, *, mode="sampled"):
    """Orient tracked cross-play results to the focal policy regardless of the recorded seat."""
    counts = {name: [0, 0, 0] for name in opponents}
    for row in rows:
        if row["mode"] != mode or row.get("rival_policy") is None:
            continue
        first, second = row["policy"], row["rival_policy"]
        if first == focal and second in counts:
            opponent, won = second, row["win"]
        elif second == focal and first in counts:
            opponent, won = first, not row["win"]
        else:
            continue
        counts[opponent][2 if row["timeout"] else 0 if won else 1] += 1
    return {name: tuple(count) for name, count in counts.items()}


def main():
    import argparse
    from random import Random

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix", type=Path, help="pilot evaluation.jsonl with cross-play outcomes")
    parser.add_argument("--focal", required=True)
    parser.add_argument("--opponents", nargs="+", required=True)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    if args.focal in args.opponents:
        parser.error("Exclude the focal snapshot from the historical pool.")
    with args.matrix.open() as stream:
        results = matrix_results(map(json.loads, stream), args.focal, args.opponents)
    print(json.dumps(dict(focal=args.focal, results=results, weights=historical_weights(args.opponents, results),
                          sample=sample_historical(Random(args.seed), args.opponents, results)), indent=2))


if __name__ == "__main__":
    main()
