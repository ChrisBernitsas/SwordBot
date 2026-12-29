"""Measure frozen actor forward passes with synchronous device round trips."""

from copy import deepcopy
import json
from statistics import median
from time import perf_counter

import torch

from learning.league_architecture_pilot import initialized
from learning.league_coordination import actors
from learning.league_exploiter_jobs import TARGET


@torch.inference_mode()
def main():
    torch.set_num_threads(1)
    _, frozen, temperatures, _ = next(row for row in actors() if row[0] == TARGET)
    actor = initialized(frozen, temperatures, False, False).eval()
    generator = torch.Generator().manual_seed(4129)
    results = {}
    devices = ["cpu"]
    if torch.backends.mps.is_available():
        devices.append("mps")
    if torch.cuda.is_available():
        devices.append("cuda")
    for device in devices:
        model = deepcopy(actor).to(device)
        results[device] = {}
        for size in (6, 64, 512, 4096):
            data = torch.randn(size, 1, actor.encoder[0].in_features, generator=generator)
            def run():
                state, _ = model.encode_sequence(data.to(device), None)
                return model.logits(state).cpu()
            for _ in range(8):
                run()
            times = []
            for _ in range(40):
                start = perf_counter()
                run()
                times.append(perf_counter() - start)
            results[device][size] = median(times) * 1000
        generator.manual_seed(4129)
    print(json.dumps({"forward_and_copy_median_ms": results}, indent=2))


if __name__ == "__main__":
    main()
