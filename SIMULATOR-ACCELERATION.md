# Simulator acceleration, first prototype

## Completed exploiter comparison

All four offline runs completed exactly 8,000,000 server ticks. The local archive at `out/acceleration-v1/exploiter-archive.json` indexes 113 existing files (353,393,496 bytes) with SHA-256 hashes, including all checkpoints, endpoints, per-duel logs and the launcher log. It includes every update summary and evaluation point. Original files remain in `out/league-exploiter-v1` and its adjacent launcher log. The final promotion holdout stayed sealed.

Scores give a timeout half credit. Each endpoint used 192 duels per archived opponent per inference mode, including reciprocal policy orientation and mirrored player slots. Both training seeds used the same evaluation panel, so repeated scores on that panel are dependent.

| Policy | Sampled archive mean | Greedy archive mean | Sampled vs B-73907 | Greedy vs B-73907 |
|---|---:|---:|---:|---:|
| Frozen B-73907 | 50.10% | 49.90% | 47.40% | 50.00% |
| 48 fights, two seeds | 50.10% | 50.16% | 49.74% | 49.48% |
| 4,096 fights, two seeds | 51.30% | 51.25% | 52.08% | 52.60% |

The frozen sampled self-match scored 47.4% on this finite panel. The 4,096-fight endpoints scored 51.0% and 53.1% against their target. They averaged 51.6% against the approach specialist (frozen baseline 45.8%) and 50.8% against V3 (frozen baseline 53.6%). Neither arm showed a decisive competitive breakthrough.

| Batch / seed | PPO updates | Sampled archive endpoint | Greedy archive endpoint | Overall server ticks/s |
|---|---:|---:|---:|---:|
| 48 / 421103 | 1,305 | 50.00% | 49.58% | 8,542 |
| 48 / 451177 | 1,303 | 50.21% | 50.73% | 6,052 |
| 4,096 / 421103 | 15 | 50.52% | 51.04% | 8,845 |
| 4,096 / 451177 | 16 | 52.08% | 51.46% | 8,835 |

The sampled target curves crossed 50% repeatedly, with intermediate scores from 45.3% to 53.6% for the 48-fight arm and 47.9% to 52.6% for the 4,096-fight arm. The reported wall rates include evaluation and checkpointing. One 48-fight run spent 1,043 seconds collecting versus 732 seconds on its other seed. The logs establish the slowdown in collection and do not identify its cause.

## Where training spends its time

Measured on the Apple M4 (Mac16,1, 24 GiB) with eight workers, 192 frozen B-73907 versus B-73907 fights per repetition and one PPO update from the same initial weights. The bounded benchmark shares production cohort, policy, physics and PPO code. It wraps its own cohort dispatch to measure payload cost. It excludes worker warmup, diagnostic hashing and evaluations.

| Python stage | Representative result |
|---|---:|
| Collection wall time | 2.451 s |
| PPO update wall time | 0.468 s |
| Simulator stage, summed worker wall time | 13.011 s |
| Learner observation and feature generation, summed worker wall time | 0.445 s |
| Learner inference and sampling, summed worker wall time | 1.501 s |
| Control decode and decision bookkeeping, summed worker wall time | 0.780 s |
| Explicit pickle encode and decode | 0.074 s parent, 0.043 s summed workers |
| Queue payload | 28.62 MB total across four waves |
| Unattributed dispatch capacity | 3.072 worker-seconds of 18.966 available |
| Estimated wave imbalance within that interval | 3.026 worker-seconds |

Dispatch capacity combines worker idle time, queueing, transport and process-executor overhead. The imbalance estimate uses time relative to the slowest task in each wave and cannot separate OS preemption from true idle time.

A separate instrumented eight-cohort wave attributes exclusive CPU time by module. Physics and duel code took 2.90 CPU-seconds, packet scheduling and tracking 2.02, and targeting 1.65. Other Python code, built-ins and native calls took 10.69. The historical opponent's inclusive observation, scalar inference, sampling and control path took 3.00 CPU-seconds and ran inside the simulator stage. That inclusive figure overlaps the exclusive totals. The three classified simulator categories exclude some built-ins and dataclass work. Replacing just targeting reduced its exclusive category to 0.19 CPU-seconds in the native profile. Learner inference already runs in batches, but averaged only 3.4 decisions per batch in this fixture.

## Prior art and implemented scope

The inspected upstream checkout, `f9182eac`, uses contiguous NumPy arrays for arena state, masked dynamics and resets, a delay ring and dense time-by-arena rollout buffers. It batches learner and rival work across environments in the trainer. The published 296,159 median environment steps/s on an M4 Max measures rollout collection plus PPO with 32,768 arenas and 128 ticks per rollout. The 2.44M figure is for the simulator benchmark. The port target here includes independent client clocks, packet queues, tracking and scheduled application, so the reference workloads differ. [Upstream engine](https://github.com/robbiebusinessacc/rl-mc-pvp-bot/blob/f9182eac4f2402c7ddbbaa9c237e18939f060f6d/pvpbot/sim/env.py) · [Collector](https://github.com/robbiebusinessacc/rl-mc-pvp-bot/blob/f9182eac4f2402c7ddbbaa9c237e18939f060f6d/pvpbot/train/run.py) · [Training throughput](https://github.com/robbiebusinessacc/rl-mc-pvp-bot/blob/f9182eac4f2402c7ddbbaa9c237e18939f060f6d/docs/04-controller.md)

The original C++20 prototype runs the flat-floor Survival targeting kernel on contiguous input and output buffers. Its query holds the client eye, selected yaw and pitch, public target bounds and floor configuration. The Python scheduler still chooses the yaw source, supplies client-visible state, processes packet events and applies combat mechanics. The adapter is explicit and restricted to offline benchmarking. Production collection continues using the independent Python picker.

| Benchmark | Python | C++ prototype | Comparison |
|---|---:|---:|---:|
| Targeting, 32,768 prepacked queries | 57,002/s | 9,695,154/s | ~170× kernel peak in this fixture |
| Targeting with query packing and result decoding | 57,002/s | 262,655/s | 4.61× |
| Targeting through the scalar Python adapter | 57,002/s | 334,818/s | 5.87× |
| Scheduled simulation, one worker, scripted opponents | 5,145 ticks/s | 6,562 ticks/s | 1.28× |
| End-to-end update, eight workers | 8,711 ticks/s | 8,855 ticks/s | 1.02× |

Tables use medians of three warmed runs for each configuration. End-to-end Python ranged from 8,554 to 8,741 ticks/s. Native ranged from 8,163 to 8,938 ticks/s. The end-to-end adapter calls C++ once per pick to preserve the existing scheduler boundary. The batch kernel measurement excludes Python marshalling and the cross-duel scheduling required to fill a batch. Its speed does not translate directly to training. The end-to-end runs overlap enough that the current prototype has no established training speedup.

### Parity and adoption gate

- All 32,768 seeded fixture results matched Python exactly in pick kind, impact point and target ID. The targeted regression covers the reach threshold and lateral face, overlap, floor intersections and a non-pickable target.
- The first and follow-up free-running duel windows and Trial 2 receipt-driven tracking produced 119,808 exact Python/C++ pick comparisons. All ten callbacks in the recorded stationary boundary session matched the recorded cache kind and ID. The native picker preserves the existing replay residuals and handler order discrepancies.
- All 80 benchmark duels matched in final HP, outcome, tick count, clicks, attack requests, accepted hits and velocity packets. The 192-fight PPO fixture produced exactly the same digest of outcome rows, action statistics, learner trajectories and critic observations on each run. It produced 25,519 server ticks and 25,284 decisions in every run. PPO likelihood parity and the reported update metrics also matched.
- Adoption requires exact differentials across a wider held-out synthetic and recorded corpus, ordered packet and damage event comparisons, worker-count determinism and sustained end-to-end speedup. The current prototype passes the bounded checks above. It remains outside production training.

### CPU batches, GPU inference and deployment

A local Torch microbenchmark measured the frozen actor encoder and logits with synchronous input and output transfer. It used one CPU thread and synthetic inputs. Sampling, observation generation and PPO updates were outside this microbenchmark.

| Batch | CPU | Apple MPS |
|---:|---:|---:|
| 6 | 0.017 ms | 0.525 ms |
| 64 | 0.043 ms | 0.519 ms |
| 512 | 0.207 ms | 0.497 ms |
| 4,096 | 1.508 ms | 0.717 ms |

Keep inference on CPU for the current cohort widths. GPU inference merits another measurement when batches regularly reach thousands of decisions. That test should include action sampling, return transfers, numerical parity and scheduling overhead. Colab deployment remains untested. A Linux CPU build of the prototype needs a C++20 compiler and the Python benchmark dependencies. A future Colab comparison should keep the simulator offline, use allowed frozen artifacts, and measure the allotted host's CPU throughput and preemption before considering CUDA. Live clients, raw recordings, proprietary binaries and account materials stay local.

## Next milestone

Batch historical-opponent CPU inference across ready duels and replace pickled per-decision object graphs with packed arrays. Measure the changes independently with the same bounded fixture. Then prototype one C++ event-wave shard that owns a useful span of the scheduler and movement kernels. Use stable duel IDs, explicit client and server clocks, deterministic queue tie-breakers and per-duel random streams. Keep client-visible and authoritative state in distinct arrays and retain a diagnostic event output for exact replay comparisons.

Use bounding-box queries and collision-world interfaces as extension points. Keep inventory, equipment, block and terrain representations outside the flat-floor math kernels until their reference mechanics are established. Preserve Python as the independently runnable reference and retain the same parity gates for each compiled phase.

## Reproduction

Run from the rollout worktree using the local Torch environment. Output logs and the binary live under ignored `out/`.

```sh
PY=../SwordBot/out/rl-venv/bin/python
mkdir -p out/acceleration-v1
"$PY" -B -m learning.exploiter_archive out/league-exploiter-v1 \
  --output "out/acceleration-v1/exploiter-archive-$(date +%Y%m%d-%H%M%S).json"
"$PY" -B -m physics.targeting_benchmark --build --library out/acceleration-v1/targeting.so \
  --recordings ../SwordBot/recordings
"$PY" -B -m learning.acceleration_benchmark --detailed
"$PY" -B -m learning.acceleration_benchmark --library out/acceleration-v1/targeting.so --detailed
"$PY" -B -m learning.acceleration_inference
```

## Follow-up

The [native event-wave milestone](NATIVE-EVENT-WAVE.md) benchmarks historical inference batching, packed rollout IPC and a stateful native movement shard.
