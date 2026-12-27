"""Summarize a completed action study and paired scenario effects."""

import argparse
import json
from pathlib import Path
from random import Random
from statistics import mean

from learning.curriculum_env import STAGES

STYLES = (*STAGES, "Counterstep")


def read(root):
    cases = {}
    for folder in sorted(path for path in root.iterdir() if path.is_dir()):
        manifest = json.loads((folder / "manifest.json").read_text())
        key = manifest["network"], manifest["movement"], manifest["seed"]
        rows = list(map(json.loads, (folder / "progress.jsonl").read_text().splitlines()))
        if rows[-1]["event"] != "complete":
            raise ValueError(f"{folder} is incomplete")
        cases[key] = folder, rows
    return cases


def outcomes(cases, network, movement, style, mode):
    result = {}
    for (net, move, seed), (folder, _) in cases.items():
        if (net, move) == (network, movement):
            for row in json.loads((folder / f"{style.lower()}-{mode}.json").read_text()):
                result[seed, row["seed"], row["side"]] = row["win"]
    return result


def win_delta(left, right):
    if not left or left.keys() != right.keys():
        raise ValueError("expect matching model seeds, scenarios and seats")
    # Group both mirrored seats and model seeds into one unit for each scenario.
    scenarios = sorted({key[1] for key in left})
    blocks = [mean(int(left[k]) - int(right[k]) for k in left if k[1] == scenario)
              for scenario in scenarios]
    rng = Random(7293)
    estimates = sorted(mean(rng.choices(blocks, k=len(blocks))) for _ in range(2000))
    return dict(delta=mean(blocks), interval=[estimates[50], estimates[1949]])


def report(cases):
    for (net, move, seed), (_, rows) in cases.items():
        complete = rows[-1]
        selected = next(r["stage"] for r in rows if r["event"] == "selection"
                        and r["ticks"] == complete["selected_ticks"])
        scores = [r for r in rows if r["event"] == "held_out"]
        training = [r for r in rows if r["event"] == "update"]
        result = dict(network=net, movement=move, seed=seed, selected_stage=selected + 1,
                      selected_ticks=complete["selected_ticks"], ticks=complete["ticks"],
                      elapsed=complete["elapsed"], throughput=complete["ticks"] / sum(
                          (r["ticks"] - (training[i - 1]["ticks"] if i else 0)) / r["throughput"]
                          for i, r in enumerate(training)),
                      gates=complete["gates"],
                      held_out={f'{r["style"]}-{r["mode"]}': {
                          key: r[key] for key in ("wins", "matches", "timeouts", "dealt", "received",
                                                  "targeting", "hit_per_tap", "behavior", "actions")
                      } for r in scores})
        print(json.dumps(result))
    for style in ("Retaliation", "Counterstep"):
        for mode in ("greedy", "sampled"):
            for factor, fixed in (("movement", "gru"), ("movement", "mlp"),
                                  ("network", "independent"), ("network", "joint")):
                arms = ((fixed, "joint"), (fixed, "independent")) if factor == "movement" else (
                    ("mlp", fixed), ("gru", fixed))
                a, b = (outcomes(cases, *arm, style, mode) for arm in arms)
                print(json.dumps(dict(style=style, mode=mode, factor=factor, fixed=fixed, **win_delta(a, b))))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    report(read(args.root))


if __name__ == "__main__":
    main()
