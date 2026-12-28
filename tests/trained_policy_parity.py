"""Replay real recorded client states through the shared Java engine and Torch."""

import argparse
import json
from pathlib import Path
from random import Random
import subprocess
import tempfile

from diagnostics.deploy_lab import OUT
from diagnostics.trained_policy import Model, Reference, VERSIONS, snapshot


def recorded_inputs(path):
    snapshots, target_id, count = [], None, 0
    with path.open() as stream:
        for row in map(json.loads, stream):
            event = row["type"]
            if event == "round_start":
                target_id, count = row["round"]["human_entity"], 0
                snapshots.append(None)
            elif event in {"round_end", "round_stop"}:
                target_id = None
            elif event == "tick" and target_id is not None and count < 100:
                target = next((p for p in row["others"] if p["id"] == target_id), None)
                if target is None:
                    snapshots.append(None)
                else:
                    snapshots.append(snapshot(row["me"], row["motion"], row["health"], target))
                    count += 1
    assert sum(state is not None for state in snapshots) >= 100, "Too few recorded inputs"
    return snapshots


def run(recording):
    import torch

    torch.set_num_threads(1)
    states = recorded_inputs(recording)
    with tempfile.TemporaryDirectory() as name:
        directory = Path(name)
        subprocess.run(["javac", "-d", name, "src/TrainedPolicy.java", "tests/TrainedPolicyReplay.java"], check=True)
        for version in VERSIONS:
            model = Model.load(OUT / f"harder-{version}/best.pt")
            export = directory / f"{version}.bin"
            export.write_bytes(model.export())
            for sampled in (False, True):
                rng, ref = Random(120), Reference(model)
                lines, expected = [], []
                for state in states:
                    if state is None:
                        lines.append("reset")
                        ref.reset()
                        continue
                    draws = [rng.random() for _ in model.heads] if sampled else []
                    lines.append(" ".join(map(str, (*state, *draws))))
                    expected.append(ref.tick(state, draws or None))
                java = subprocess.run(["java", "-cp", name, "com.example.TrainedPolicyReplay", str(export)],
                                      input="\n".join(lines), capture_output=True, text=True, check=True)
                max_feature = max_logit = 0.
                for line, (features, logits, choices) in zip(java.stdout.splitlines(), expected, strict=True):
                    actual_features, actual_logits, actual_choices = map(json.loads, line.split("|"))
                    max_feature = max(max_feature, max(abs(x - y) for x, y in zip(actual_features, features, strict=True)))
                    max_logit = max(max_logit, max(abs(x - y) for x, y in zip(actual_logits, logits, strict=True)))
                    assert actual_choices == choices, (version, sampled, actual_choices, choices)
                assert max_feature < 2e-6 and max_logit < 5e-5, (max_feature, max_logit)
                print(f"{version} {'sampled' if sampled else 'greedy'}: {len(expected)} matching decisions, "
                      f"max feature error {max_feature:.3g}, max logit error {max_logit:.3g}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recording", type=Path, nargs="?", default=Path("recordings/managed-max-fixed/oneclient.jsonl"))
    run(parser.parse_args().recording)
