# Native event-wave milestone

The [resident combat follow-up](NATIVE-RESIDENT-COMBAT.md) adds the complete flat-ground combat path and V2 policy batches. This document records the earlier milestone.

This milestone measures two changes inside the existing Python PPO collector and adds a native flat-ground movement shard. Production still uses Python. The native prototype runs offline and sends no network traffic. Frozen models and the final promotion holdout were left untouched.

## Historical inference and rollout transport

The experimental collector groups independent feed-forward historical opponents by snapshot and sampling mode at their actual client input boundaries. Each duel retains its own random stream, history and sampled actions. Within a duel, catch-up ticks still apply one action before requesting the next. Recurrent opponents keep their existing scalar path. The PPO learner, cohort sizes, rewards and optimization remain the same for paired comparisons.

Packed IPC replaces per-decision tuples on the wire with contiguous double-precision feature, reward, value and log-probability buffers, byte-sized action choices, and episode metadata. The learner currently restores the original objects. Both changes are opt-in through `Rollouts(batch_rivals=True, packed=True)` with the usual worker argument. Packing applies on multiprocessing workers.

The following M4 results are medians of three paired runs. Each run collects the same 192 frozen B-73907 fights and performs one PPO update on a fresh copy of the weights. Checks cover 25,519 server ticks and 25,284 learner decisions per run. All four variants have identical serialized decision and result digests at cohort width six.

| Eight-worker variant | Ticks/s, median | Observed range | Queue payload | Worker codec time, summed |
|---|---:|---:|---:|---:|
| Scalar rivals, object payload | 9,291 | 6,565–9,337 | 28.62 MB | 0.035 s |
| Batched rivals only | 9,069 | 7,674–9,622 | 28.62 MB | 0.041 s |
| Packed payload only | 6,882 | 5,926–8,765 | 25.46 MB | 0.119 s |
| Both | 6,471 | 5,164–9,346 | 25.46 MB | 0.134 s |

Packing reduced transport bytes by 11.1%. Encoding and reconstructing the objects added work. Keep this mode off for current training. A useful next transport should expose packed feature and critic buffers directly to PPO and should avoid packing a Python object graph at the worker.

| Four-worker width | Mean learner batch | Mean historical batch | Scalar rival ticks/s | Batched rival ticks/s |
|---:|---:|---:|---:|---:|
| 12 | 5.90 | 4.72 | 5,360 | 6,654 |
| 24 | 11.04 | 7.88 | 5,199 | 5,510 |
| 48 | 20.90 | 13.41 | 5,413 | 5,799 |

These width comparisons use one run per cell. The speed trend favors testing batching with wider ready sets, with considerable timing variation at narrower widths. Within each width, scalar and batched rivals produced identical full trajectory digests. Across widths, exact client features, choices, rewards, outcomes and critic inputs match when compared by seed. Episode completion order and floating-point log-probability arithmetic can vary with learner batch shape. These wider cohorts are benchmarks and do not change production PPO batching.

## Native scheduler and movement

The C++20 shard retains a contiguous vector of arena records across calls. Each arena owns client and server motion, C03 position and rotation reporting state, outbound FIFO timing, and inboxes. Its event loop merges independent client frame clocks, server deadlines, and packet delivery deadlines. It handles zero or multiple input ticks per frame, client order at equal timestamps, frame-boundary S12 application, per-connection FIFO under pre-seeded asymmetric delay and jitter, sprint and sneak flag ordering, ground movement, jumping, slowdown under an explicit use state, and server shadow travel and player push scans.

The packed path runs a block of server waves through one call. The interactive path suspends at the next actual client input in each ready arena. It returns one borrowed buffer of local request rows and accepts one reusable action buffer for the group. Server motion is available only through the diagnostic snapshot API. The interactive result for a later catch-up tick depends on the submitted preceding action. Python supplies seed-derived clocks and link samples at setup. Tests can provide an inbound S12 receipt as an external event. The native loop never reads a recorded future pose.

Both paths currently implement the movement projection of the duel scheduler. Damage, attack dispatch, item-use transitions, tracker packets, rendered opponent observations, and policy feature generation still need a native implementation. The low-level slowdown flag is already-resolved use state. The prototype cannot produce complete native duel outcomes or native PPO rollouts yet. Future terrain work should extend the queried collision world and keep equipment and item-use state out of flat-floor travel math.

### Exact differential and recorded replay

- 32 deterministic synthetic arenas exercised 2,560 server waves, 4,988 logical client steps, and 25,308 movement, sprint and sneak packet stages. Python and C++ agreed exactly on projected packet contents, stage and sequence order, local movement, and server pose, motion and fall distance. Both native interfaces also matched exactly.
- All 21 preserved passive normal and sprint knockback trajectories matched the Python recurrence for all 377 client steps. Velocity entered through the native frame inbox as raw S12 values. The Python recorder residual remains the same for that scoped movement replay.
- The active OneClient movement window matched exactly over 475 client steps with sampled sprint bindings and over the same 475 with five diagnostic sprint starts derived from existing wire events. Each replay started from one observed state. The wire-derived replay remains an input reconstruction experiment.
- A focused test checks two velocity receipts draining during a frame with zero logical ticks, then a two-tick catch-up frame with explicit use slowdown and sneak. It checks that the second request observes movement after the first response. Packed and batched worker parity is also tested with swapped roles, asymmetric latency, legacy feed-forward and conditional opponents, sampled and greedy inference, and aligned critic inputs.

### Width and boundary costs

Single process on the M4, three repeats at each width, 96 server waves per arena. These are movement-shard ticks. Clocks, action tapes and delays are packed up front. The interactive replay submits precomputed actions through Python and exercises the real suspension boundary. It contains no policy forward pass or opponent-observation generation.

| Arenas | Native resident ticks/s | One server wave + binary snapshot ticks/s | Interactive replay ticks/s | One-time input pack |
|---:|---:|---:|---:|---:|
| 1 | 3.49M | 0.73M | 0.28M | 0.6 ms |
| 8 | 4.81M | 2.79M | 0.95M | 3.2 ms |
| 32 | 4.61M | 4.01M | 1.40M | 18.2 ms |
| 128 | 4.18M | 4.10M | 1.48M | 67.5 ms |
| 512 | 3.86M | 3.49M | 1.43M | 221.1 ms |
| 2,048 | 3.52M | 3.05M | 1.36M | 1,032 ms |
| 4,096 | 3.05M | 2.64M | 0.99M | 2,270 ms |

The Python scheduler with the same open-loop movement actions ran at 4.63k ticks/s in this single-process fixture and also processed its usual tracker and targeting work. This is a workload comparison. With one-time input packing charged to this short tape, the 128-arena interactive path is about 162k ticks/s. The packed input preparation dominates that short-run result. The 4,096-arena run also loses throughput after preparation, so wider is not always better.

> The subsequent [resident tracking milestone](NATIVE-RESIDENT-TRACKING.md) adds causal opponent pose, targeting and a dense V2 spatial prefix to this shard.

## Next engineering gate

Start with shards of roughly 128–512 arenas. Keep the arenas alive and supply reusable action buffers. Generate clocks and link samples in compact buffers or natively with exact seeded fixtures. Bring client targeting, tracker and observation encoding into the native event loop next and call Python only for flat policy batches. Validate close-range targeting and packet order in the existing recorded replays before adding melee. Then port damage and knockback, compare complete combat transcripts and outcomes, and measure end-to-end simulated ticks with actual sampling and PPO. Hundreds of thousands of *training* ticks per second remains a target. The movement numbers establish headroom for that target.

## Reproduction

Run from the acceleration worktree. Results from this run are in ignored `out/acceleration-wave-v1`.

```sh
PY=../SwordBot/out/rl-venv/bin/python
"$PY" -B -m learning.acceleration_benchmark
"$PY" -B -m learning.acceleration_benchmark --batch-rivals
"$PY" -B -m learning.acceleration_benchmark --packed
"$PY" -B -m learning.acceleration_benchmark --batch-rivals --packed
"$PY" -B -m learning.acceleration_benchmark --workers 4 --cohort-size 48 --batch-rivals
python3 -B -m physics.event_wave_benchmark --build --library out/acceleration-wave-v1/wave.so \
  --recordings ../SwordBot/recordings --widths 1 8 32 128 512 2048 4096
```

The [combat schema v2 benchmark](COMBAT-SCHEMA-V2.md#acceleration-and-throughput) adds the v2 spatial observation prefix to the wave library. It measures resident buffers and Python conversions separately and preserves the existing movement replay checks.
