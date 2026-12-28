"""Export trusted local checkpoints for the managed OneClient bot and replay its decisions."""

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import struct
from zipfile import ZipFile

from diagnostics.deploy_lab import OUT

VERSIONS = ("v3", "v4")


@dataclass
class Model:
    state: dict
    temperatures: tuple
    yaw: tuple
    pitch: tuple
    divisors: tuple

    @property
    def heads(self):
        return (len(self.yaw), len(self.pitch), 3, 3, 2, 2, 2)

    @classmethod
    def load(cls, path):
        import math
        import torch
        from learning.curriculum_env import YAW, PITCH

        checkpoint = torch.load(path, weights_only=True, map_location="cpu")
        state = checkpoint["policy"]
        features = state["encoder.0.weight"].shape[1]
        if features == 38:
            yaw, pitch, divisors = YAW, PITCH, (180., 72., 1.)
        elif features == 40:
            # An expanded checkpoint must describe its training bins and two
            # appended client-visible RTT features explicitly.
            schema = checkpoint.get("live_schema", {})
            if schema.get("features") != "core38-own-rtt-opponent-rtt":
                raise ValueError("40-input policies require a supported live_schema")
            yaw, pitch = tuple(schema["yaw_counts"]), tuple(schema["pitch_counts"])
            divisors = (schema["yaw_divisor"], schema["pitch_divisor"], schema["ping_divisor"])
        else:
            raise ValueError(f"Unsupported observation schema with {features} inputs")
        temperatures = tuple(checkpoint["temperatures"])
        model = cls(state, temperatures, yaw, pitch, divisors)
        if len(temperatures) != 7 or any(not math.isfinite(t) or t <= 0 for t in (*temperatures, *divisors)):
            raise ValueError("Invalid policy temperatures or feature scales")
        width1, width2 = (state[f"encoder.{i}.weight"].shape[0] for i in (0, 2))
        for bins in (yaw, pitch):
            if not 1 <= len(bins) <= 31 or 0 not in bins or tuple(sorted(set(bins))) != bins or any(
                    type(x) is not int or abs(x) > 600 for x in bins):
                raise ValueError("Invalid mouse bins")
        for name, size_in, size_out in (("encoder.0", features, width1), ("encoder.2", width1, width2),
                                        ("logits", width2, sum(model.heads))):
            w, b = state[name + ".weight"], state[name + ".bias"]
            if (w.shape != (size_out, size_in) or b.shape != (size_out,) or
                    not all(t.dtype == torch.float32 and torch.isfinite(t).all() for t in (w, b))):
                raise ValueError(f"Invalid weights for {name}")
        if not all(1 <= width <= 512 for width in (width1, width2)):
            raise ValueError("Unsupported layer size")
        return model

    def export(self):
        pack = struct.pack
        w1, w2 = (self.state[f"encoder.{i}.weight"] for i in (0, 2))
        parts = [pack(">4siii", b"SBP1", w1.shape[1], w1.shape[0], w2.shape[0])]
        for bins in (self.yaw, self.pitch):
            parts.append(pack(f">{len(bins) + 1}i", len(bins), *bins))
        parts.append(pack(">10d", *self.divisors, *self.temperatures))
        for layer in ("encoder.0", "encoder.2", "logits"):
            for kind in ("weight", "bias"):
                values = self.state[f"{layer}.{kind}"].flatten().tolist()
                parts.append(pack(f">{len(values)}f", *values))
        return b"".join(parts)


def bundle(jar):
    models = {v: Model.load(OUT / f"harder-{v}/best.pt").export() for v in VERSIONS}
    with ZipFile(jar, "a") as target:
        if any(f"assets/swordbot/policies/{v}.bin" in target.namelist() for v in VERSIONS):
            raise ValueError("Rebuild the bot JAR before bundling checkpoints")
        for version, data in models.items():
            target.writestr(f"assets/swordbot/policies/{version}.bin", data)


def snapshot(me, motion, health, target):
    return [*me["pos"], *motion, me["yaw"], me["pitch"], health, me["hurt"], int(me["ground"]),
            int(me["sprinting"]), *target["pos"], target["yaw"], target["hurt"],
            int(target["ground"]), int(target["sprinting"])]


def reference_observation(a):
    from types import SimpleNamespace as N
    from physics.movement import ClientMovement

    return N(own=N(movement=ClientMovement(tuple(a[0:3]), tuple(a[3:6]), bool(a[10]),
                                           sprint_ticks=int(a[11])),
                   yaw=a[6], pitch=a[7], health=a[8], hurt_time=a[9]),
             opponent=N(feet=a[12:15], yaw=a[15], hurt_time=a[16], on_ground=a[17], sprinting=a[18]))


class Reference:
    """Use the original policy and feature functions for v3/v4 parity."""
    def __init__(self, model):
        from learning.action_study import FeedForward
        self.policy = FeedForward(model.heads, temperatures=model.temperatures)
        self.policy.load_state_dict(model.state)
        self.reset()

    def reset(self):
        from learning.curriculum_env import Features
        self.features = Features()
        self.older = (0.,) * 7

    def tick(self, raw, draws):
        import torch
        core = self.features.encode(reference_observation(raw))
        features = (*core, *self.older, 0.)
        self.older = core[-7:]
        with torch.no_grad():
            logits, _, _ = self.policy(torch.tensor(features), None)
        choices = []
        for i, head in enumerate(logits.split(self.policy.heads)):
            if draws is None:
                choice = head.argmax().item()
            else:
                cumulative = head.double().softmax(-1).cumsum(-1).tolist()
                choice = next((j for j, edge in enumerate(cumulative) if draws[i] < edge), len(cumulative) - 1)
            choices.append(choice)
        self.features.last_action = tuple(choices)
        return features, logits.tolist(), choices


def replay(path):
    references = {}
    count, worst = 0, 0.
    with path.open() as source:
        for row in map(json.loads, source):
            if row["type"] != "policy_decision":
                continue
            version = row["policy"]
            if version not in references:
                references[version] = Reference(Model.load(OUT / f"harder-{version}/best.pt"))
            ref = references[version]
            if row["reset"]:
                ref.reset()
            elif count == 0:
                # Recorder may have restarted mid-round. Wait for a known history origin.
                continue
            expected, _, choices = ref.tick(row["input"], row.get("draws"))
            error = max(abs(x - y) for x, y in zip(expected, row["features"], strict=True))
            if error > 2e-6 or choices != row["choices"]:
                raise ValueError(f"{path}:{row['seq']} parity failed (feature error={error}, "
                                 f"Python={choices}, Java={row['choices']})")
            worst = max(error, worst)
            count += 1
    if not count:
        raise ValueError(f"No replayable policy decisions in {path}")
    print(f"{path}: {count} live decisions match Python (max feature error {worst:.3g})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recording", type=Path, nargs="+")
    args = parser.parse_args()
    for recording in args.recording:
        replay(recording)
