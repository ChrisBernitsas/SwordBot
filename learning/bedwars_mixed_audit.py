"""Reconstruct the old scenario correlations and verify the new rollout wiring without training."""

import argparse
from collections import Counter
from dataclasses import replace
import json
from pathlib import Path
from random import Random

from learning.bedwars_mixed import HISTORICAL, MixedJob, RTT_RANGES
from learning.bedwars_train import training_jobs as archived_jobs
from learning.curriculum_env import reward_delta
from learning.pilot import GAMMA
from physics.duel import EndReason, Outcome


def audit_archive(run):
    import torch

    manifest = json.loads((run / "manifest.json").read_text())
    if manifest["historical_fraction"] or manifest["rollout_sampler"] != "per_duel_v1":
        raise ValueError("expected the archived scripted eight-worker curriculum")
    with (run / "progress.jsonl").open() as stream:
        matches = sum(row["matches"] for row in map(json.loads, stream) if row["event"] == "update")
    rng = Random(manifest["seed"])
    counts = Counter((style, band) for _, _, style, band, *_ in
                     archived_jobs(rng, matches, profile=manifest["chosen_profile"]))
    state = torch.load(run / "latest.pt", weights_only=True, map_location="cpu")
    if rng.getstate() != state["rng"]:
        raise ValueError("reconstructed job sequence differs from the stored scenario RNG")
    result = {}
    for (style, band), count in sorted(counts.items()):
        result.setdefault(style, {})[band] = count
    loss = Outcome(EndReason.DEATH, 1)
    timeout = Outcome(EndReason.TIMEOUT, None)
    late_loss = reward_delta(0., 20., loss, 0, 0.)
    passive = reward_delta(0., 0., timeout, 0, 20.)
    print(json.dumps(dict(matches=matches, original_style_by_band=result, scenario_rng_verified=True,
                          terminal_examples=dict(loss_tick_100=GAMMA**99 * late_loss,
                                                 loss_tick_360=GAMMA**359 * late_loss,
                                                 timeout_tick_360=GAMMA**359 * passive)), indent=2))


def verify_rollouts(run, workers):
    import torch

    from learning.action_study import FeedForward
    from learning.bedwars_rollout import Rollouts, mixed_reference_snapshots, policy_snapshot
    from learning.bedwars_train import FEATURES, SIZES

    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    frozen = mixed_reference_snapshots()
    checkpoint = torch.load(run / "checkpoint-008254.pt", map_location="cpu", weights_only=True)
    model = FeedForward(SIZES, input_features=FEATURES, temperatures=checkpoint["temperatures"])
    model.load_state_dict(checkpoint["policy"])
    snapshot = policy_snapshot(model, checkpoint["temperatures"])

    def jobs_for(rng):
        styles = (*HISTORICAL, "Reset", "BlockTrade", "CriticalReentry", "JumpBlockRush")
        for i, name in enumerate(styles):
            job = MixedJob(rng.randrange(1 << 48), i % 2, name, "verification", "close",
                           ("mixed", "diamond"), RTT_RANGES[i % len(RTT_RANGES)], 20)
            yield replace(job, potential_scale=.08 if i % 2 else 0.)

    recorded = []
    for count in sorted({1, workers}):
        collector = Rollouts(count, frozen)
        try:
            episodes, _ = collector.collect(snapshot, Random(2181), jobs_for, 1, lambda: None)
        finally:
            collector.close()
        result = []
        for episode in episodes:
            row = episode.result()
            expected = 1 if row["win"] else -1
            if abs(row["reward"] - expected) > 1e-8 or abs(sum(d.reward for d in episode.trajectory) - expected) > 1e-8:
                raise AssertionError("episode return differs from terminal objective")
            steps = [(d.features, d.choices, d.log_prob, d.value, d.reward) for d in episode.trajectory]
            result.append((row, steps))
        if recorded and recorded != result:
            raise AssertionError("mixed job decisions differ across worker counts")
        recorded = result
        print(json.dumps(dict(smoke_workers=count, bouts=[{"style": r["style"], "ticks": r["ticks"],
                          "reward": r["reward"], "rtt": r["rtt"]} for r, _ in recorded])))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--smoke-workers", type=int, choices=(1, 2), help="collect six fights, with no PPO update")
    args = parser.parse_args()
    audit_archive(args.run)
    if args.smoke_workers:
        verify_rollouts(args.run, args.smoke_workers)


if __name__ == "__main__":
    main()
