# Phase 1 parallel rollout collection

The [completed eight-worker overnight review](RL-BEDWARS-OVERNIGHT-MP-RESULTS.md) reports sustained throughput, held-out performance and behavioral replays.

The Bedwars PPO collector advances the authoritative Python scheduler to each learner input boundary. It batches observations from up to six independent duels in a cohort. Depending on the player clocks, one server tick can produce zero or several learner decisions. PPO consumes whole duel trajectories and runs in the parent after collection reaches 4,096 server ticks with the last complete cohort included. Scripted and historical opponents keep their existing observation-only control paths.

The legacy single-process collector shares a Torch sampler across active duels. Its samples depend on which bouts are still in the batch. It remains the default when the worker flag is omitted. The optional path seeds a separate learner stream from each duel's scenario seed. Geometry, clocks, packet jitter, simulator mechanics and opponents already use isolated scenario or opponent state. These changes apply to Bedwars rollout collection. Evaluation and other trainers retain their existing behavior.

## Collection design

`--rollout-workers 1` selects the new sampler with serial collection. Values 2–8 use persistent spawned processes with one Torch intra-op thread each. Each process runs the same six-duel batching and Python scheduler. The parent takes one immutable CPU policy snapshot per PPO update. A process reuses the decoded snapshot across that update's cohorts. Frozen historical models, if enabled, are loaded once per worker. The parent retains all optimizer state and is the only process that updates weights.

Cohorts are accepted in submission order. The parent advances its scenario RNG only through the accepted prefix, so speculative completion and cancellation cannot change the next update's jobs. Lookahead is bounded by the worker count. Unused queued cohorts are canceled, and any in-flight work is drained at the update boundary. IPC carries episode summaries, action counts and feed-forward PPO decisions. The parent restores the unchanged zero hidden state before calling the existing optimizer.

Correctness coverage checks identical sampled actions, observations, rewards, log probabilities, terminal outcomes, accepted scenario RNG state and PPO parameters with 1, 2 and 3 workers. It uses asymmetric timing, a frozen-policy opponent and a second snapshot on the same workers. A separate test changes the other duel in a batch and checks the seeded duel's choices and outcomes. The legacy sampler and new sampler use different random sequences. Reproducibility applies across worker counts within the new mode.

All 159 Python tests passed in the Torch environment. A single-update trainer integration with two workers and temporary synthetic checkpoints also passed.

Performance is unmeasured in this phase. Cohort imbalance, IPC serialization, spawn cost and discarded lookahead at the rollout cutoff can limit scaling. Evaluation, PPO and checkpointing remain serial. No compiled simulator or alternative rules were introduced.

## Benchmark after the overnight job finishes

From the separate worktree, run six full collection and PPO updates per configuration. This reads the frozen V3 checkpoint and prints metrics without writing checkpoint files. The 1, 2 and 4 worker runs should produce the same accepted tick counts, outcomes and final policy digest. Worker count 0 reports the legacy baseline.

```sh
cd "$HOME/Desktop/Bedwars AI/SwordBot-rollout-mp"
../SwordBot/out/rl-venv/bin/python -B -m learning.rollout_benchmark \
  --v3 ../SwordBot/out/engagement-baselines/v3.pt \
  --workers 0 1 2 4 --updates 6
```

Use the end-to-end ticks per wall second to compare configurations. The report also includes collection wall time, PPO wall time and accepted-cohort stage timings. Stage times sum across workers and may exceed wall time. The wall timings include any lookahead drain and process overhead. To check timing sensitivity, repeat with `--workers 4 2 1 0`.

To opt in on a subsequent Bedwars run, add `--rollout-workers N` to the training command and choose a fresh output directory. A new worktree needs its own local copies of frozen V3/V4 and the comparison verdict if using the long-run launcher. The benchmark above only needs read access to frozen V3.

## Overnight switch preflight

This worktree has verified local copies of frozen V3/V4 and the continuation verdict for the `current` profile. The transplanted starting tensors and temperatures match the serial run's saved initialization. The scenario generator, scripted mixture, optimizer configuration, eight-hour cap and checkpoint cadence match the serial run. Leave `--historical` unset. The alternate collector uses per-duel action sampling, so a fresh rollout is reproducible across multiprocessing counts and uses a different random sequence from the legacy sampler.

After the serial worker reaches `stopped`, screen the full worker grid and confirm any qualifying result. The selector requires matching deterministic ticks, outcomes and final policy hashes against the one-worker collector, and at least 2× end-to-end speed over worker count 0 on both measurements.

```sh
../SwordBot/out/rl-venv/bin/python -B -m learning.rollout_benchmark \
  --v3 out/engagement-baselines/v3.pt --workers 0 1 2 4 6 8 \
  --updates 6 --recommend | tee out/rollout-switch-benchmark.jsonl
```

The final JSON row reports `recommended_workers`. Zero means keep the serial configuration. The current standalone launcher does not resume a stopped run in place. It leaves that run's latest checkpoint, periodic checkpoints, and logs available in its original output directory.
