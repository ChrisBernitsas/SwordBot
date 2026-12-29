"""Reduce complete frozen-gradient batches without treating nested sizes as independent."""

import argparse
from collections import defaultdict
from itertools import combinations
import json
from pathlib import Path

import torch

from learning.bedwars_space import ACTION_NAMES


def summarize(vectors):
    x = torch.stack(vectors)
    norms = x.norm(dim=1)
    if x.shape[0] < 2 or (norms == 0).any():
        raise ValueError("Need at least two nonzero gradients")
    unit = x / norms[:, None]
    sim = [float(unit[i] @ unit[j]) for i, j in combinations(range(len(x)), 2)]
    return dict(l2=norms.mean().item(), l2_min=norms.min().item(), l2_max=norms.max().item(),
                variance_trace=x.var(dim=0, unbiased=True).sum().item(), cosine=sum(sim) / len(sim),
                cosine_min=min(sim), cosine_max=max(sim))


def read_report(path):
    with (path / "batches.jsonl").open() as stream:
        rows = list(map(json.loads, stream))
    seeds = defaultdict(set)
    data = defaultdict(list)
    for row in rows:
        size, seed = row["fights"], row["seed"]
        if seed in seeds[size]:
            raise ValueError("Duplicate seed and gradient batch size")
        seeds[size].add(seed)
        data[size].append(torch.load(path / row["filename"], weights_only=True, map_location="cpu"))
    if not data or len({frozenset(s) for s in seeds.values()}) != 1:
        raise ValueError("Complete the same independent replicates at each size")
    report = {}
    for size, vectors in sorted(data.items()):
        report[size] = {"replicates": len(vectors), **{k: summarize([v[k] for v in vectors]) for k in ("actor", "encoder")},
                        "heads": {name: summarize([v["heads"][i] for v in vectors])
                                  for i, name in enumerate(ACTION_NAMES)}}
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("path", type=Path)
    args = p.parse_args()
    torch.set_num_threads(1)
    print(json.dumps(read_report(args.path), indent=2))


if __name__ == "__main__":
    main()
