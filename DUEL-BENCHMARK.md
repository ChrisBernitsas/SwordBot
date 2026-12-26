# SwordBot reference rollout benchmark

The later [client fidelity audit](DUEL-FIDELITY-RESULTS.md) compares the mapped default against this historical client. Use `--client-model legacy` in the scheduled reproduction commands below for this report's original behavior.

The unchanged physics baseline is `c462596`. It was fast-forwarded into `main` after all 84 tests passed and the two recorded replay suites reproduced 410/528 and 569/814 combined movement/attack handler mismatches. This is a tested reference with documented timing limits. It is the parity target for any accelerated implementation.

## Workload and measurement

The benchmark host identifies itself as Mac16,1, Apple M4, 4 performance cores and 6 efficiency cores, 24 GiB RAM, macOS 26.6.2, with native arm64 CPython 3.14.7. The handoff describes an M4 Pro. The numbers below were measured on the connected M4 host.

Each run replays 320 episodes with seed 19 and a 360 server-tick cap. The ten Easy/Medium/Hard/Max pairings each get 32 matches. Each seed produces swapped slots with equal gear, full unenchanted diamond armor and diamond swords, and the same initial placement and opponent seeds. The starts are 3.2–4.8 blocks apart with a sampled heading and a 15° aim offset per player. A timeout counts as a draw. There are no walls or external game clients. A successful server tick is one **environment step for the whole duel**. Controller decisions are counted separately. In the latency mode the number of decisions per server tick can vary.

- **Direct:** The immediate-delivery historical `Duel.step` interface. Both opponents choose from their respective beginning-of-step views.
- **Causal:** The reference scheduler with one client tick each per server tick and zero modeled link delay. Decisions use the applied client views through `step_observed`.
- **Latency:** The same scheduler with separately phased frame clocks, seeded frame/server jitter, asymmetric 20 and 75 ms nominal RTT, and occasional stalls on the slower frame clock. The work profile follows the swapped setup into the swapped slot.

Each worker runs independent episodes and returns only episode summaries. Workers warm up with one local match, then start together. Timed wall time spans the earliest worker start to the last finish, including resets and scripted decisions. Worker CPU seconds divided by wall time give average logical cores occupied, and dividing again by 10 gives the fraction of host CPU capacity consumed by the workers. RSS is the sum of individual process high-water marks, with a maximum for any worker. It includes interpreter and warmup memory and can count shared pages multiple times. It excludes parent and OS memory. Process startup, results printing, model inference, feature tensor packing, rollover storage, and learner updates are outside the throughput measurement.

## Throughput and scaling

Values are medians over three runs for causal and two for direct and latency. Rounded rates are duel environment steps/s. The ranges show every run's minimum and maximum.

| Mode | Workers | Steps/s median | Steps/s range | Decisions/s median | CPU cores / host share | Sum / max peak RSS (MiB) |
| --- | ---: | ---: | --- | ---: | --- | --- |
| Direct | 1 | 8,077 | 8,071–8,082 | 16,153 | 1.00 / 10.0% | 25.1 / 25.1 |
| Direct | 8 | 43,355 | 43,096–43,613 | 86,710 | 7.61 / 76.1% | 221.7 / 27.9 |
| Causal | 1 | 7,415 | 7,285–7,466 | 14,831 | 1.00 / 10.0% | 25.2 / 25.2 |
| Causal | 2 | 14,385 | 13,626–14,464 | 28,770 | 1.99 / 19.9% | 55.0 / 27.5 |
| Causal | 4 | 27,886 | 26,955–28,552 | 55,771 | 3.96 / 39.6% | 110.1 / 27.5 |
| Causal | 8 | 39,446 | 37,993–40,030 | 78,892 | 7.57 / 75.7% | 221.7 / 27.9 |
| Causal | 10 | 38,827 | 38,793–39,206 | 77,654 | 8.01 / 80.1% | 277.6 / 27.9 |
| Latency | 1 | 6,735 | 6,580–6,890 | 13,418 | 1.00 / 10.0% | 25.1 / 25.1 |
| Latency | 4 | 26,286 | 26,227–26,344 | 52,366 | 3.97 / 39.7% | 109.7 / 27.5 |
| Latency | 8 | 36,605 | 36,175–37,035 | 72,923 | 7.68 / 76.8% | 222.0 / 27.9 |
| Latency | 10 | 34,839 | 33,237–36,440 | 69,404 | 7.88 / 78.8% | 277.0 / 28.0 |

Eight workers gave the highest tested median in both scheduled modes. The causal speedup was 5.32× at eight workers. Going from eight to ten raised summed peak RSS by about 56 MiB and yielded no throughput gain. Four workers delivered 71% of the eight-worker causal rate and 72% of the latency rate. This leaves CPU headroom for a future learner on the same machine.

## Outcome fixtures

The paired setups are fixed across process counts. A separate full causal check produced outcome digest `54d30fdf` at 1, 2, 4, 8 and 10 workers. The command reports win counts, timeouts, match length, final HP, scripted press count, server attack attempts, accepted damage events and emitted velocity updates. Server outcomes are benchmark diagnostics. Opponent controllers read only local state and delivered opponent observations.

| Mode | Duel ticks | Slot A / B wins | Timeouts | Mean ticks | Final HP/player | Input presses / server attempts / accepted | Velocity sends |
| --- | ---: | --- | ---: | ---: | ---: | --- | ---: |
| Direct | 82,114 | 195 / 88 | 37 | 256.61 | 4.93 | 6,836 / 6,274 / 6,100 | 6,084 |
| Causal | 78,267 | 167 / 122 | 31 | 244.58 | 3.65 | 7,017 / 6,782 / 6,579 | 6,548 |
| Latency | 82,024 | 149 / 153 | 18 | 256.32 | 2.74 | 8,801 / 8,407 / 6,943 | 6,896 |

In causal mode, Max beat Hard 28–4 and Hard beat Medium 27–2 with three draws. In latency mode, Hard beat Max 17–15. These are seed-fixed reference results. Turn, frame and packet order can affect outcomes, so benchmark labels are not strength ratings. In particular, the equal-clock modes show a slot A advantage despite swapped setups. Comparing rate across these modes also compares their different trajectories and action mixes.

The four controllers matched all 640 Java fixture outputs, including seeded strafe and aim-noise decisions, turn limits, and quantized yaw and pitch at default sensitivity. The mapping uses the simulated pre-turn own yaw as the live head-yaw proxy and a 10-tick maximum local hurt flash. The BotBrain slab test only gates issuing the press. The existing simulator still decides targeting and hit admission. There is no real-client input path in the port.

## Profile and optimization choice

Single-worker `cProfile` runs covered 20 full episodes per mode. Percentages below use inclusive time relative to `run_match` and overlap. They identify where to optimize, and the standalone throughput rates above were measured without the profiler.

| Function | Causal | Latency |
| --- | ---: | ---: |
| Client player picking | 28.0% | 25.5% |
| Flat-floor ray trace inside picking | 16.8% | 15.1% |
| Movement tick across client and server | 17.2% | 15.7% |
| Float32 conversions | 15.5% | 14.2% |
| Dataclass replacement | 14.4% | 13.3% |
| Scripted opponent decisions | 8.9% | 8.2% |
| Packet sends | 2.4% | 4.1% |
| Packet delivery | 1.8% | 2.0% |

The causal profile made about 910,000 float32 conversions and 71,500 dataclass replacements in 4,835 server ticks. It picked a target 9,670 times for 428 scripted presses. The largest first opportunity is skipping geometry when the click handler cannot consume a target, after checking the miss-counter and item-use boundaries for parity. The repeated scalar float packing and state allocation justify testing a compiled kernel that crosses the Python boundary once per batch.

Use a **compiled CPU batch with contiguous arrays** for the first accelerator prototype. Keep Python as the independent oracle. Start with the measured picking and movement hot path using typed fields, and benchmark widths such as 32, 128, 512 and 2,048 before adding worker shards. Preserve the Java float rounding points and mixed-precision position arithmetic. Compare client and server snapshots, exact wire velocity, outcome and handler ordering on recorded-input tests and seeded stress cases before extending to the scheduler. For latency, keep per-duel ordered event storage and integer timestamps and batch across independent duels. Keep policy input limited to applied observations, and collect detailed packet traces on demand. Delay shared-memory IPC until a learner-facing batch interface exists. This work leaves the reference physics and scheduler unchanged.

Both upstream projects support the batch boundary, with different timing tradeoffs. **rl-mc-pvp-bot** stores state in NumPy arrays, uses masked resets and observation rings, and reports 2.43M default or 1.18M realism-enabled steps/s at width 4,096 on M4 Max using pre-generated actions. Its geometry and damage simplifications and coarser scheduling make those figures unsuitable as a SwordBot forecast. [Engine](https://github.com/robbiebusinessacc/rl-mc-pvp-bot/blob/main/pvpbot/sim/env.py), [throughput methodology](https://github.com/robbiebusinessacc/rl-mc-pvp-bot/blob/main/docs/02-physics-engine.md#throughput)

**TenetOne** combines NumPy state arrays and fixed-size packet rings with shared-memory worker shards and small pipe notifications. Its Java golden fixtures are a precedent for validating the accelerated path. Its whole-tick delays and randomized order inside a server tick trade fidelity for simpler batching. The inspected project did not provide a comparable M4 measurement or an identifiable reuse license. These are design references and the benchmark uses SwordBot's own code. [Simulator](https://github.com/zeyadhost/TenetOne/blob/master/mcpvp/sim/duel.py), [worker transport](https://github.com/zeyadhost/TenetOne/blob/master/mcpvp/rl/vec.py), [golden checks](https://github.com/zeyadhost/TenetOne/blob/master/tests/test_golden.py)

## Collection budget and reproduction

Eight latency workers imply about **27 seconds per million**, **46 minutes per 100 million**, or **7.6 hours per billion** duel steps on the measured host for environment and scripted decisions alone. Four latency workers imply roughly 38 seconds per million with more headroom for inference and the learner. These are rollout-only projections at the measured rates. Training throughput needs a separate measurement with inference, batch packing and optimizer updates in the loop.

```sh
python3 -B -m physics.benchmark --mode causal --episodes 320 --workers 1 2 4 8 10 --repeat 3
python3 -B -m physics.benchmark --mode direct --episodes 320 --workers 1 8 --repeat 2
python3 -B -m physics.benchmark --mode latency --episodes 320 --workers 1 4 8 10 --repeat 2
python3 -B -m physics.benchmark --mode causal --episodes 20 --profile /tmp/sword-causal.prof
python3 -B -m physics.benchmark --mode latency --episodes 20 --profile /tmp/sword-latency.prof
python3 -B -m pstats /tmp/sword-causal.prof
```

In `pstats`, use `sort cumulative` and `stats 25`. The executable Java fixture can also be regenerated directly:

```sh
oracle_dir=$(mktemp -d)
javac -d "$oracle_dir" src/BotBrain.java tests/ScriptedOracle.java
java -cp "$oracle_dir" com.example.ScriptedOracle | shasum -a 256
```
