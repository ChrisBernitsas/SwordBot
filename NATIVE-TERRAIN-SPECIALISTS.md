# Native terrain, throughput and re-entry specialists

This phase preserves the Python simulator, original opponents and V2 checkpoint format. The resident fragment backend and shard benchmark are opt-in. No sustained training, checkpoint promotion or live round was started. The promotion holdout stayed sealed.

## Recorded re-entry and bounded search

The prior [re-entry analysis](HUMAN-REENTRY-BENCHMARK.md) distinguishes turn-and-run from backpedaling using recorded local movement keys and yaw. A knockback impulse often overlaps those inputs. In the later live A162/B162 re-entry index, 35 of 48 episodes had positive human damage margin, eight had negative margin and five tied. The human landed a critical in **34 of 35** positive episodes and **one of eight** negative episodes. Median visible launch gap and takeoff-to-first-hit timing were **6.57 blocks / 405 ms** for positive episodes and **6.58 blocks / 407 ms** for negative episodes. The bot struck first in 28 of the 35 positive exchanges. The data supports testing a descending counter-entry and short attack-then-use sequence. It leaves the optimal launch point and the contribution of individual inputs unresolved.

The new controller shifts the launch point using client-visible closure. It can hold S while tracking, turn and run, or choose between exits based on observed outward motion. Descent, local pick geometry and visible hurt time gate taps. The dedicated evaluator enforces a rolling CPS limit on the client decision clock. Short blocking and spacing periods follow the first tap. The sprint branch controls forward and sprint inputs separately from attack. An optional reset reacts to an applied velocity event when a grounded jump is eligible. The two finalists both omitted that reset branch. Their occasional takeoffs after a velocity receipt were incidental to other branches.

The search ran 12 parameter combinations and three controls, 32 bouts each against sampled A162/B162. Selection used half-credit score, then damage margin. Confirmation used a disjoint seed root and 24 bouts per rival and inference mode with mirrored seats, mixed/diamond gear, independent directional delay/jitter, close/approach/long starts and 6/12/30 CPS. The requested cap applies to the specialist and modern opponent. Scripted and legacy opponents retain their original cadence. The balanced probes have small independent geometry counts per condition.

| Opponent | Sampled A162 | Sampled B162 | Greedy A162 | Greedy B162 | General panel W–L–T (score) |
|---|---:|---:|---:|---:|---:|
| ReentrySelective | 12–11–1 | 13–8–3 | 9–14–1 | 10–11–3 | 55–56–9 (49.6%) |
| ReentryPressure | 13–9–2 | 14–5–5 | 10–13–1 | 10–11–3 | 56–55–9 (50.4%) |
| HumanReentryTimed | 8–12–4 | 11–9–4 | 8–14–2 | 8–11–5 | 41–65–14 (40.0%) |
| HumanReentryLive | 7–13–4 | 9–10–5 | 8–14–2 | 9–11–4 | 36–64–20 (38.3%) |
| Tuned Spacer | 9–10–5 | 11–6–7 | 7–9–8 | 9–10–5 | 65–36–19 (62.1%) |

The general panel contains Max, Fixed, P4, FourRule and B-73907. ReentryPressure scored **63.5%** against the sampled V2 anchors together and **45.8%** against greedy. Against sampled V2, it was **12–3–1 at 12 CPS** and **6–9–1 at 30 CPS**. Against Fixed it went 5–19–0. ReentrySelective accepted 361 of 368 taps against sampled V2 and ReentryPressure accepted 464 of 598. Those matchup-specific rates support keeping both as specialists and retaining Spacer for broader coverage.

The offline opponent factory exposes ReentryMixed, ReentryRun, ReentryBack, ReentrySelective and ReentryPressure. The search adapter supplies timed budget and velocity feedback. Existing training distributions are unchanged. Keep pursuit, hit selection, resets, block trading and variable strafing as separate probes before combining them so that their contribution can be measured.

## Recorded-state counterfactuals

The refined analyzer keeps all **68** measured turn-and-run/backpedal exchanges from the later A162/B162 trace, including unsuccessful ones. There were 49 positive, five even and 14 negative margins. Accepted incoming hits include fresh damage and stronger overrides. The comparison after a human critical was:

| Incoming accepted hits | Windows | Positive / negative margin | Median human HP dealt / received | Same-window attack followed by use | Median launch gap |
|---|---:|---:|---:|---:|---:|
| One | 48 | 46 / 2 | 4.20 / 2.80 | 44 observed matches | 6.61 blocks |
| Two | 2 | 2 / 0 | 4.20 / 2.66 | 2 observed matches | 7.49 blocks |

In R107.1 and R112.1, the bot's first hit was an ordinary fresh hit for 1.68 HP through block. Its second was a blocked critical override for another 0.98 HP, five and seven server ticks later. The human dealt 4.20 HP on the intervening exchange, with attack preceding use by 0.070 and 0.061 ms respectively on Lunar's monotonic trace. R107.1 started with the human critical. R112.1 started with the bot hit. Both favored the human by 1.54 HP, and one underlying round was lost. In the one-hit group the bot struck first in 41 of 48 windows, and attack-to-use had a median of 0.068 ms among paired events. The two-hit sample is too small for a timing prescription. The second accepted call in both windows was additional damage rather than another fresh hit.

The fork harness selected ten cuts before the recorded turn or backpedal from three declared strata. Each cut restores independent server and client positions/motion, server resistance, weapons/armor, delayed opponent views, movement reporter anchors and available bot action history. It uses measured monotonic client tick starts and server tick-begin spacing aligned on the same Mac. Logged packet-phase offsets and per-round directional proxy delays pace regenerated attacks and movement. Matched pre-cut attack/use/action and velocity packets can be carried in flight. Eight in-flight movement reports were reconstructed from their nominal outbound deadline because C03 has no unique pairing key. No subsequent recorded pose, health or damage outcome is applied to a fork. Recorded human inputs and logged bot actions are used only by the open-loop control. The experimental branches use visible inputs and play against frozen inference.

The control reproduced the accepted-hit counts on **6/10 cuts**, including both two-hit cases. Mean absolute damage-margin error was **1.06 HP**. Absolute alignment, partly processed client ticks, queue ambiguity, interpolation progress, unlogged item-use/jump cooldown state and the live policy's original RNG remain limits. The reconstruction is a timed diagnostic, and observed differences below that baseline error are weak evidence of causality.

The search tested 22 settings, including single-factor changes to takeoff delay, launch distance, attack/use order, W release, S delay, turn-away timing and retreat distance, plus six joint settings. Each ran to death or the 600-tick continuation cap. The strongest restored setting went **2–8–0** versus **1–9–0** for both unchanged controls. It removed block and shortened the turn-away/return sequence. The other selected setting went 1–9–0 with better restored damage margin, using block-first and delayed takeoff. Both were then evaluated in full fresh duels on a separate seed bank with both V2 anchors, Max, Fixed and P4.

| Setting | Sampled V2 W–L–T (score) | Greedy V2 W–L–T (score) | Max/Fixed/P4 W–L–T (score) |
|---|---:|---:|---:|
| Unchanged ReentryPressure | 24–19–5 (55.2%) | 21–18–9 (53.1%) | 31–37–4 (45.8%) |
| Unchanged ReentrySelective | 26–18–4 (58.3%) | 20–22–6 (47.9%) | 29–37–6 (44.4%) |
| Best restored, joint-6 | 18–29–1 (38.5%) | 18–29–1 (38.5%) | 21–49–2 (30.6%) |
| Second restored, joint-4 | 14–28–6 (35.4%) | 11–28–9 (32.3%) | 6–54–12 (16.7%) |

The restored-state winners did not transfer. Keep the original specialists available and use the forks for diagnostics. The confirmed two-hit pattern is consistent with mitigation and a stronger override, and does not establish that the human should stop after an exposed one-hit trade. Clone additional mid-fight state only where it improves the open-loop control, and select future variants on complete fresh bouts before adopting them.

## End-to-end native throughput

Apple M4 Mac16,1, 24 GiB, PyTorch 2.9.1. Median of three disposable collection-plus-PPO updates, 64 decisions per arena, saved A162 initialization, and the existing late-league mix. Timings exclude cold setup/evaluation. Benchmarks wrote no models. The worker memory figure sums per-worker peaks and can count shared pages twice.

| Mode | Arenas | Median sim ticks/s | Best | Collection s | PPO s | Learner + workers peak MiB |
|---|---:|---:|---:|---:|---:|---:|
| Python archived decisions, separate entropy | 512 | 18,389 | 18,534 | 1.353 | 0.453 | 820 |
| Native archived observations and decode only | 512 | 21,217 | 22,757 | 1.129 | 0.408 | 822 |
| Reused PPO log-softmax only | 512 | 20,115 | 20,495 | 1.286 | 0.359 | 824 |
| Both, one process | 512 | 23,239 | 23,463 | 1.096 | 0.331 | 821 |
| Two shards | 512 | 33,884 | 34,653 | 0.635 | 0.342 | 808 + 1,212 |
| Four shards | 512 | 45,361 | 46,689 | 0.393 | 0.335 | 808 + 2,117 |
| Four shards | 1,024 | **48,015** | 48,794 | 0.712 | 0.666 | 1,093 + 2,423 |
| Four shards, two learner CPU threads | 512 | 46,574 | 47,854 | 0.395 | 0.311 | 809 + 2,120 |
| Six shards, two learner CPU threads | 768 | 44,107 | 48,755 | 0.632 | 0.485 | 952 + 3,183 |
| Eight shards, two learner CPU threads | 768 | 47,654 | **49,628** | 0.551 | 0.497 | 951 + 4,090 |
| Single pool, flat | 128 | 19,344 | 20,079 | 0.344 | 0.085 | 598 |
| Single pool, 1–3-block bridges | 128 | 19,173 | 20,638 | 0.345 | 0.089 | 599 |

The 512-arena optimized single pool spent median 0.376 s on archived inference and sampling, 0.236 s on dispatch, 0.098 s on native scheduling/physics/observation and 0.119 s packing. PPO spent 0.045 s preparing minibatches, 0.179 s on forward/loss, 0.085 s on backward/clipping and 0.020 s in Adam. The optimized pool initialized in 0.186 s. Four 256-arena shards took 1.38 s cold. At 1,024 arenas the parent spent median 0.699 s publishing the snapshot and waiting for workers, then 0.013 s merging. The workers keep local inference, arena state and archive caches, and publish fixed-size buffers to one shared PPO learner. Each rollout uses an immutable learner snapshot. There is no per-decision IPC.

Expanded historical policies reuse their native 99-feature rows and dispatch their decoded actions directly. Torch retains original recurrent/conditional evaluation and per-duel sampling. Older observation schemas retain the Python route. Scripted controllers remain Python pending per-opponent profiling and parity. The PPO path reuses normalized log probabilities for likelihood and entropy with the same loss coefficients, epochs, minibatch weighting, GAE and optimizer.

CPU versus MPS total inference was **0.77 vs 3.13 ms** at 512 rows and **2.59 vs 4.42 ms** at 2,048. MPS forward alone was faster at 2,048, **0.40 vs 1.05 ms**. The probes matched actions, with maximum likelihood error 5.73e-6. A cloud/CUDA comparison needs persistent device buffers and an amortized inference and sampling boundary. At 1,024 arenas, the 0.666 s learner update alone would cap the tested shape near 100k ticks/s even with instantaneous collection. Improvements to both dispatch and PPO are needed. These benchmarks reach neither sustained 50k nor 100k. The upstream 296k uses a different workload. [Architecture comparison](NATIVE-FRAGMENT-PPO.md#architecture)

## Terrain and fidelity

The resident collector resets static worlds in place with owned geometry. Coplanar platforms, gaps, 1–3-block bridges, edge sneak, full-block ledges and walls, targeting occlusion, landing and void death use the Python and native movement/scheduling references. There is no change to frozen model schemas. The native interface is ABI 6 and needs a rebuilt library. The original flat floor and its scored-timeout semantics are preserved.

The optional terrain patch describes the known nominal floor layer. An opt-in, client-visible voxel channel is needed for walls and stacked elevations before terrain-aware learning. Future mutable blocks should enter as ordered observed block updates, with the authoritative block grid separate. The pool currently accepts finite scored bouts. The reference and finite-wave layer support administrative truncation. The resident reset path still needs a pre-reset observation and a GAE bootstrap that cannot leak credit across that reset.

Terrain coverage includes packet order, authoritative state, wall occlusion, edge movement and void rewards, with separate draw and timeout classification. Resident fragments and archived action decoding match reference fixtures. One versus four shards matched actions, observations, masks, rewards and 109 completed bouts over four updates, with joint likelihood error at most 1.91e-6 and actor, critic and Adam states within tolerance. Six recorded-boundary combat replays retained 554 exact S12 vectors, with zero acceptance, resistance and wire-presence mismatches. Tracker parity held on 9,313 ticks and 556 pose/head receipts. The previous nine block-use state discrepancies in 1,513 ticks remain. Terrain parity is simulator evidence and has not been measured in a new live session.

## Next learning stage

Use multiple independent lineages and keep all references frozen. A proposed starting mix is **40%** current peer/self-play, **25%** rotating historical policies, **10%** independent exploiter specialists, **15%** varied scripts and **10%** close-range rehearsal. Keep a uniform sampling floor in the weighted archives so old and distinct strategies remain available. Freeze the opponent snapshot during collection.

For the next reviewed budget, use **50% fixed 30 CPS**, **30% uniform 12–29** and **20% uniform 4–11** independently for each player. The previous comparison found low-cap gains and weaker 30-CPS results after broadly randomizing. Cross cap, asymmetric latency, phase, equipment, starting health, distance and player slots in evaluation. Keep all validated controls available and enchantments disabled. Stage terrain from wide platforms through bridges, ledges and occlusion after providing the relevant visible channels. Leave block placement until inventory, client placement inputs and ordered block events have parity.

Keep imitation optional and temporary. Begin with simulated sprint-jump closure and observed-velocity jump timing. Assign confidence to human labels, and keep ambiguous actions for outcome analysis. Judge the stage using sampled and greedy reciprocal matchups, archived reference retention, worst equipment/latency cells and results against re-entry specialists. Track competitive strength per million decisions and per wall-clock hour, with a separately sealed promotion set.

## Reproduce

```sh
PY=../SwordBot/out/rl-venv/bin/python
RUN=out/sustained-v2-native-overnight-20261230-b
"$PY" -B -c 'from physics.native_event_wave import build; build("out/wave-terrain-pool.so")'
"$PY" -B -m learning.reentry_search "$RUN" out/reentry-specialist-confirm --workers 4
"$PY" -B -m learning.reentry_counterfactual out/v2-live-162 "$RUN" out/reentry-restored-confirm --workers 4
"$PY" -B -m learning.native_pool_benchmark "$RUN" --library out/wave-terrain-pool.so \
  --backend parity --width 64 --length 64 --workers 4 --repeats 4
"$PY" -B -m learning.native_pool_benchmark "$RUN" --library out/wave-terrain-pool.so \
  --backend shards --width 1024 --length 64 --workers 4 --repeats 3
"$PY" -B -m learning.native_pool_benchmark "$RUN" --library out/wave-terrain-pool.so \
  --backend pool --world bridge --width 128 --length 64 --repeats 3
```

Local artifacts are under out/reentry-specialist/confirmation, out/reentry-specialist/counterfactual-expanded and out/native-terrain-bench. The raw recordings, prior CPS results and frozen models remain in their original locations.
