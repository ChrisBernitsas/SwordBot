# Human versus Max and Fixed rule

The server and both clients agree on **27 completed rounds** in one managed session. Max occupied rounds 1–12 at 8 blocks and Fixed occupied rounds 13–27 at 10 blocks. Both style and distance changed in a fixed order. There was no randomized crossover. The results describe this session with this player.

Preserved copies and their SHA-256 manifest are in `recordings/managed-max-fixed/`. The originals were left in place. The server came from `recordings/duel.8NVJh6a7/server.jsonl`, Lunar from `1798397721997-1738443950987676658.jsonl`, and OneClient from `1798397721988-9546867611528156518.jsonl`. All three traces have continuous sequences, monotonic elapsed clocks, and clean shutdown markers. Both clients match all 54 start and end boundaries by session, round, server tick, distance and opponent. No server tick-end or client tick sampled in a fight differed from 20 armor points and item ID 276. The reset supplies unenchanted diamond gear. The recorder does not inspect enchantment tags or durability.

## Results by matchup

| Live opponent | Human W–L–D | Mean duration | Mean ending HP human / bot | Median first accepted hit | Bot landed first |
|---|---:|---:|---:|---:|---:|
| Max at 8 blocks | 5–7–0 | 12.19 s | 1.40 / 3.67 | 0.700 s | 10/12 first hits dealt by bot |
| Fixed at 10 blocks | 5–9–1 | 6.65 s | 0.80 / 2.40 | 0.898 s | 10/15 first hits dealt by bot |

### Input, damage and openings

| Matchup and actor | Physical down edges | Swings/s | Attack sends/s | Fresh / override / hurt-rejected / no damage call | Critical signature, accepted (overrides) |
|---|---:|---:|---:|---:|---:|
| Max, human | 837 (5.72/s) | 5.70 | 1.05 | 109 / 3 / 41 / 0 | 32 (3) |
| Max, bot | unavailable | 1.02 | 0.96 | 140 / 0 / 1 / 0 | 5 (0) |
| Fixed, human | 639 (6.41/s) | 6.41 | 3.35 | 121 / 42 / 171 / 0 | 91 (42) |
| Fixed, bot | unavailable | 9.81 | 9.81 | 136 / 43 / 797 / 1 | 96 (43) |

The human's cached opponent picks were **153/837 (18.3%)** in Max rounds and **334/639 (52.3%)** in Fixed rounds. These match human attack send counts. A cached pick is the recorder's input-time snapshot. It is not a successful damage event. The bot queues taps internally, so its C0A swing and C02 send rates are available, while physical CPS and unfulfilled injected taps are unavailable. Of 1,606 in-round attack sends, 1,605 pair to server handlers under the constrained FIFO and time check. Round 27 contains one extra bot send without an in-round server counterpart. The analyzer leaves that send unpaired without classifying its damage fate.

The first accepted hit of the entire fight carried a human critical signature twice, both versus Fixed. Those rounds yielded one win and one draw. The human's own first accepted hit carried a critical signature in nine rounds, with **5 wins, 3 losses and 1 draw**. The other 18 rounds yielded **5 wins and 13 losses**. This association does not establish an opener advantage independent of opponent style, positioning or airborne state. A critical signature is derived from measured 12 raw incoming damage on an 8-damage diamond sword while the attacker is descending airborne. Critical animation and the effective attack attribute are absent from this trace. Overrides use accepted damage, the pre-hit resistance window and stronger raw damage. Damage rejected after reaching the damage handler is distinct from a handler with no damage call.

### Knockback, movement and combos

Mean velocity uses the target-directed S12 integer packet divided by 8,000. Displacement uses the target's authoritative feet at the packet-send boundary and later server tick ends. Samples are censored after a subsequent accepted hit to that target, at death, and at the round boundary. These are server-reported trajectories and do not identify the exact client application tick.

| Recipient | Packets | Mean wire H / Y | +1 tick H / Y (n) | +3 ticks H / Y (n) | +5 ticks H / Y (n) |
|---|---:|---:|---:|---:|---:|
| Human against Max | 140 | .882 / .440 | .555 / .401 (130) | 1.363 / 1.020 (128) | 1.953 / 1.304 (128) |
| Max | 109 | .825 / .445 | .499 / .340 (102) | .985 / .932 (100) | 1.380 / 1.204 (100) |
| Human against Fixed | 136 | .441 / .317 | .251 / .251 (123) | .563 / .658 (119) | .769 / .739 (115) |
| Fixed | 121 | .803 / .396 | .349 / .252 (113) | .595 / .795 (109) | .743 / 1.006 (98) |

Fixed traveled less after being hit. The incoming horizontal wire means were close. Among grounded bot targets hit by sprinting humans, incoming means were essentially identical at **.887 H / .461 Y** for Max (92 packets) and **.891 H / .461 Y** for Fixed (57). Sustained close trades, player movement and the different censored sample populations matter for displacement. These traces give no basis to infer a special Fixed knockback reduction.

Fixed's **outgoing** wires were about half Max's horizontal magnitude. At the server, Max was sprinting for **140/140** accepted attacks and Fixed for **15/179**, even though the clients sampled sprint on roughly 95% and 99% of their respective ticks. Fixed sent 15 start-sprint and zero stop-sprint actions, whereas Max sent 158 starts and 149 stops. This is consistent with continuous local sprint restarting without a new reported flag after server-side clearing. It does not prove which restart path fired on every tick. Fixed sustained much closer spacing and more frequent hits despite many resistance rejections.

| Live movement observation | Max rounds human / bot | Fixed rounds human / bot |
|---|---:|---:|
| Lateral key share | 7.3% / 62.1% | 3.0% / 79.2% |
| Direct left/right changes | 8 / 61 | 1 / 47 |
| Short W release/repress near an attack send | 15 / 142 | 81 / 0 |
| Jump takeoff with jump held within 150 ms after own S12 | 1 / 98 | 11 / 73 |
| Server tick ends in center-distance bands <2 / 2–3.4 / >3.4 blocks | 28 / 641 / 2256 | 66 / 990 / 939 |

The W-release measure is a candidate rule using up to three client ticks between release and repress and a send within ±100 ms of release. The jump measure combines a grounded-to-airborne transition, upward velocity and a recent packet receipt. Neither measures intent or reset effectiveness. Max exhibits a clear forward-release pattern. Fixed holds W. Max was harder for the human to target, despite Fixed spending a larger share of this session holding a lateral key. The recordings do not isolate the effect of strafing from spacing, hit cadence or the different openings.

A combo continues while the same attacker lands accepted damage at gaps of at most 15 server ticks and the opponent lands no intervening accepted hit. Overrides count as accepted damage. The longest runs for human / bot were **3 / 2** against Max and **5 / 4** against Fixed. At a 20-tick cutoff those maxima were **4 / 9** and **5 / 4**. At 15 ticks, accepted counters broke four human runs of length ≥2 versus Max, and broke 31 human and 45 bot runs versus Fixed. Other runs end by gap or round boundary. A counter-hit demonstrates interruption, not a deliberate escape technique.

## Controlled simulator comparison

Use Medium as the same scripted sparring partner for each candidate. Each cell contains 12 seeds mirrored across both seats, using 20 HP, unenchanted diamond sword and armor, facing each other at 8 or 10 blocks, a flat floor, independent client phases, body-yaw targeting and zero transport latency. Handler and client application delays still exist. The comparator isolates opponent and starting separation in the simulator. There is no measured human policy or motor-input replay in these results.

| Simulator matchup vs Medium | Bot wins | Attack sends/s | Accepted / sent | Accepted with sprint | Outgoing wire H / Y |
|---|---:|---:|---:|---:|---:|
| Max at 8 | 18/24 | 0.95 | 306/312 | 306/306 | .892 / .455 |
| Max at 10 | 20/24 | 0.95 | 304/306 | 304/304 | .891 / .452 |
| Fixed at 8 | 24/24 | 8.27 | 310/1500 | 24/310 | .434 / .338 |
| Fixed at 10 | 22/24 | 8.48 | 300/1568 | 24/300 | .436 / .337 |

The simulation reproduces the main cadence and outbound sprint/knockback contrast even with a different opponent. Live Fixed sends slightly more often and has slightly lower vertical outgoing wire speed. The scripted comparison has mean incoming horizontal wire magnitude near .894–.897 for both bots, above the live values of .825 and .803. Human sprint, jump, aim, collision and spacing differ from the proxy. These results therefore do not calibrate simulator win rates against humans. A future comparison should cross both styles at **8, 12 and 16 blocks** with alternated order and matched gear. In this session the two styles were never tested at the same starting distance.

## Per-round scorecard

The full local `analysis.jsonl` has one object per round, including per-side input and equipment, damage handler links, raw and decoded velocity, displacement, spacing and combo records at 12, 15 and 20 ticks. The scorecard lists damage counts from the server. H/B are human/bot.

| Round | Bot | Result | Seconds | HP H/B | First hit | Accepted H/B | Hurt-rejected H/B | Longest combo H/B |
|---:|---|---|---:|---:|---|---:|---:|---:|
| 1 | max | loss | 11.61 | 0.0/13.6 | bot 1.20s | 4/13 | 0/0 | 1/2 |
| 2 | max | loss | 12.45 | 0.0/7.2 | bot 0.75s | 8/12 | 6/0 | 2/2 |
| 3 | max | loss | 12.76 | 0.0/2.4 | bot 0.65s | 11/12 | 5/0 | 1/2 |
| 4 | max | win | 12.50 | 0.8/0.0 | bot 0.75s | 12/12 | 5/0 | 1/1 |
| 5 | max | win | 11.50 | 4.0/0.0 | human 0.65s | 10/10 | 2/0 | 1/1 |
| 6 | max | loss | 13.00 | 0.0/9.6 | bot 0.70s | 7/13 | 1/0 | 1/2 |
| 7 | max | win | 11.05 | 4.0/0.0 | bot 0.70s | 9/10 | 3/0 | 1/1 |
| 8 | max | win | 12.50 | 4.0/0.0 | bot 0.75s | 11/10 | 8/0 | 2/1 |
| 9 | max | loss | 13.40 | 0.0/3.2 | bot 0.70s | 10/13 | 2/0 | 1/2 |
| 10 | max | loss | 12.81 | 0.0/2.4 | bot 0.70s | 10/13 | 6/0 | 2/2 |
| 11 | max | win | 10.55 | 4.0/0.0 | bot 0.70s | 11/9 | 2/0 | 3/1 |
| 12 | max | loss | 12.15 | 0.0/5.6 | human 0.75s | 9/13 | 1/1 | 1/2 |
| 13 | fixed | win | 6.35 | 2.4/0.0 | bot 1.20s | 14/10 | 13/52 | 3/2 |
| 14 | fixed | loss | 5.38 | 0.0/4.0 | bot 0.83s | 10/14 | 13/58 | 2/3 |
| 15 | fixed | draw | 9.25 | 0.0/0.0 | human 1.15s crit | 10/12 | 10/68 | 3/4 |
| 16 | fixed | loss | 6.75 | 0.0/3.2 | human 0.85s | 12/12 | 9/56 | 3/2 |
| 17 | fixed | loss | 7.00 | 0.0/7.2 | bot 1.25s | 7/13 | 9/49 | 2/2 |
| 18 | fixed | loss | 5.40 | 0.0/8.8 | human 0.95s | 7/12 | 11/58 | 2/2 |
| 19 | fixed | win | 6.50 | 2.4/0.0 | bot 0.85s | 15/11 | 15/46 | 3/2 |
| 20 | fixed | win | 6.25 | 4.0/0.0 | human 0.85s crit | 13/11 | 15/50 | 5/3 |
| 21 | fixed | loss | 7.20 | 0.0/2.4 | human 1.40s | 9/12 | 13/54 | 2/2 |
| 22 | fixed | win | 6.75 | 1.6/0.0 | bot 1.10s | 14/11 | 12/47 | 3/2 |
| 23 | fixed | loss | 6.45 | 0.0/4.8 | bot 0.85s | 9/12 | 7/61 | 1/2 |
| 24 | fixed | loss | 5.50 | 0.0/3.2 | bot 0.85s | 10/13 | 13/58 | 2/2 |
| 25 | fixed | loss | 6.70 | 0.0/0.8 | bot 1.00s | 11/12 | 6/58 | 2/2 |
| 26 | fixed | loss | 6.60 | 0.0/1.6 | bot 0.90s | 10/13 | 12/53 | 2/2 |
| 27 | fixed | win | 7.65 | 1.6/0.0 | bot 0.90s | 12/11 | 13/29 | 2/3 |

## Reproduction and verification

```sh
(cd recordings/managed-max-fixed && shasum -a 256 -c SHA256SUMS)
python3 -B -m diagnostics.combat_analysis recordings/managed-max-fixed > recordings/managed-max-fixed/analysis.jsonl
python3 -B -m diagnostics.combat_sim_compare > recordings/managed-max-fixed/simulator.jsonl
```

Packet association tolerates −2 to +250 ms for localhost clock granularity and queueing, validates actor and target by each round's roles, and pairs only FIFO alignments that agree. The trace correlation also ran on the preserved `click-burst.cmx4m6y8` server trace and recovered 12 fresh and 10 rejected damage calls. Regression fixtures cover fresh, rejected, override, missing handler completion, same-window association ambiguity and combo breaks.

## Future counterfactual analyzer

Select branch points at known client input and server handler boundaries. Reconstruct separate server state and each player's applied view up to the branch, carrying the last attack attribute, hurt resistance, physics state, clock phase and in-flight packets when available. Treat unknown queue contents, effective aim and movement edges as an ensemble of plausible initial states. First run the recorded choice as a short control branch. Flag windows where the control already misses measured targeting, health or displacement.

From the same initial ensemble, compare feasible controls such as tap now versus wait a tick, jump earlier versus stay grounded, adjust approach height once terrain exists, and pursue versus counterstrafe after a hit. Use a short rollout, matched timing seeds and common opponent policy or a bounded input-replay sensitivity branch. Once alternate trajectories diverge, prerecorded future inputs are merely a sensitivity assumption. Do not inject future snapshots or evaluate alternate targeting against the opponent's server-only pose.

Score hit opportunity, accepted damage, received damage, pressure, range and combo continuation at 1, 3, 5 and 10 ticks. Report paired differences and whether their sign changes across timing and state uncertainty. Low-ground positioning requires validated geometry and vertical reach, so flat-ground captures can inform the predicate without validating the terrain decision. Counterfactual results would estimate consequences under the modeled intervention. They would not identify what the human intended or predict a full alternate match.
