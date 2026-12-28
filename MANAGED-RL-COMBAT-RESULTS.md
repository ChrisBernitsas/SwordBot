# Managed localhost evaluation of learned v3 and v4

The session contains 57 scored rounds. All three traces have continuous sequence numbers, monotonic elapsed clocks and clean end markers. The clients and server agree on all 57 start and end pairs. Both players carried the expected diamond sword and full diamond armor throughout scored play. Rounds 1–11 had no human toggle sprint, as reported by the player. Lunar's local sprint flag was set on 2.7% of the sampled fight ticks in those rounds and 79.3% thereafter. All rates by policy below use rounds 12–57 unless stated otherwise.

The untouched originals were copied into `recordings/managed-v3-v4/` together with `SHA256SUMS`. Sources were `recordings/duel.JpLBeq8v/server.jsonl`, Lunar `1798421945700-16822509108897059112.jsonl`, and OneClient `1798421945713-15141080565678053639.jsonl`. The local per-round `analysis.jsonl` retains combat events and `policy-analysis.jsonl` retains decision checks and excursions. Neither trace nor derived round data is in Git.

## Outcomes and openings

| Human toggle sprint | Policy | Start distance | Human wins | Median round |
|---|---|---:|---:|---:|
| Off | v3 greedy | 4 | 0/5 | 5.56 s |
| Off | v3 sampled | 4 | 0/6 | 5.70 s |
| On | v3 greedy | 4 | 2/10 | 6.85 s |
| On | v3 sampled | 4 | 3/8 | 7.57 s |
| On | v4 greedy | 4 | 3/6 | 13.73 s |
| On | v4 sampled | 4 | 2/7 | 12.55 s |
| On | v4 sampled | 8 | 3/6 | 7.85 s |
| On | v4 greedy | 12 | 2/3 | 23.30 s |
| On | v4 sampled | 12 | 1/6 | 8.95 s |

The human went **0–11** in the initial cohort and **16–30** with toggle sprint. Median bot health on a human loss fell from 8.8 to 3.2 HP. Median human health on a sprint-enabled win was 2.05 HP. The enablement change coincides with practice and changes in tactics and opponent selection.

At four blocks, the median first accepted hit arrived **0.30 s** after the server's round marker. The bot landed first in 12/31 sprint-enabled rounds there. At eight and twelve blocks, median first hit was **0.80 s** and **1.45 s**, and the human landed first in all 15 rounds. Human opening criticals occurred in 3/31, 2/6 and 6/9 rounds at 4, 8 and 12 blocks, respectively. The human won 5/11 rounds opened with their own critical, 8/23 opened with their own regular hit, and 3/12 opened by the bot. The longer starts gave more time and changed who hit first. They were played later and only against v4, so this session cannot isolate a win-rate effect of distance, sprint, blocking, or opening criticals.

## Combat events

Attack traffic and damage counts come from the existing combat analyzer. Human clicks are physical down edges. Bot taps are model decisions, with swings measured separately. Critical signatures require 1.5× nominal damage and a falling airborne attacker at the handler. Criticals can occur while falling after knockback. The signature cannot establish a deliberate jump or jump reset.

| Cohort | Actor | Clicks or swings/s | Outgoing attacks | Accepted | Rejected | Accepted crits | Crit overrides |
|---|---|---:|---:|---:|---:|---:|---:|
| R1–11 | Human | 7.66 | 126 | 79 | 47 | 18 | 9 |
| R1–11 | Bot | 18.66 | 780 | 143 | 637 | 63 | 33 |
| R12–57 | Human | 3.56 | 903 | 470 | 433 | 276 | 87 |
| R12–57 | Bot | 14.93 | 2,739 | 583 | 2,155 | 257 | 125 |

One further sprint-enabled bot attack reached a handler without a damage call. In fair rounds the bot requested 7,789 taps, and 4,358 (56%) of them occurred at visible horizontal center separation greater than 3.6 blocks. That conservative threshold puts the whole expanded player box beyond three-block entity reach. The bot tapped on 92% of decisions within 3.4 blocks and 57% at six blocks or farther. With the existing 15-server-tick combo definition, the longest bot run was 5 accepted hits and the longest human run was 3. Lunar recorded 275 sword-use sends, 238 releases, and 360 client ticks with blocking. OneClient recorded no blocking. Those fields establish that blocking occurred. They do not identify each deliberate block-hit sequence or show that blocking caused the outcome.

| Cohort | Hit direction | Median packet horizontal / Y (blocks per tick) | Median displacement horizontal / Y at +5 server ticks | Displacement samples |
|---|---|---|---|---:|
| R1–11 | Human → bot | 0.400 / 0.361 | 0.388 / 0.965 | 65 |
| R1–11 | Bot → human | 0.400 / 0.361 | 0.716 / 0.965 | 97 |
| R12–57 | Human → bot | 0.885 / 0.461 | 0.467 / 1.249 | 342 |
| R12–57 | Bot → human | 0.400 / 0.361 | 0.996 / 0.965 | 409 |

Displacement starts at position sampled when velocity was sent and excludes another accepted hit to that victim before the measurement, dead victims and missing data. Packet and displacement medians may use different hits. The bot received stronger horizontal wire velocity and moved less horizontally over the next five ticks. Movement, movement timing, target state, and separation contribute to the displacement. The observation cannot identify a reduction in knockback itself. In fair rounds the server saw sprint on 71% of accepted human hits and 27% of accepted bot hits. The bot sprint key was held on 82% of decisions and the local client reported sprint on 92% of fight ticks. There were 259 bot sprint start and 214 stop packets, compared with 569 starts and 566 stops from the human. The lower server sprint fraction is consistent with repeated attacks clearing sprint and local movement sustaining or restarting it without immediately changing the last reported bit. The key decode and the server handler flag are separate measurements.

## Live parity and behaviors

All **11,730** paired OneClient decisions matched the original PyTorch encoder and policy using the logged pre-action inputs, action history, and sampled draws. Maximum feature error was 0.00000012. Every paired tick-end W/S/A/D/jump/sprint key agreed with Python. The post-command client body yaw and pitch agreed within 0.000047° and 0.0000019°. The live eye position and all 9,547 captured target boxes agree with the policy's pre-action position input. The box comparison covers ticks where the recorder's aim query included the human. Target body yaw also matched the adjacent preceding client tick in all 11,404 comparable decisions.

Across the fair cohort, 2,736 target attack packets paired directly to a policy tick, and the post-command body-yaw ray predicted the human for all of them. The earlier cached pick pointed at the human for 2,406 of those packets. The post-command ray also found three tap decisions with no paired attack packet. One paired tick in round 28 had a requested tap without a swing in that tick's window. These small timing and binding differences are retained in the traces. They are separate from the repeated learned taps while out of range and from hurt-resistance rejections.

| Policy | Left key | Right key | Jump requests | Observed takeoffs with grounded jump request | Forward at ≥6 blocks | Upward aim at ≥6 blocks on level poses |
|---|---:|---:|---:|---:|---:|---:|
| v3 greedy | 99.9% | 0.0% | 53 / 1,814 | 39 | 100% | 0 / 92 |
| v3 sampled | 95.9% | 0.8% | 50 / 1,591 | 39 | 97.5% | 0 / 134 |
| v4 greedy | 80.3% | 0.1% | 167 / 2,927 | 61 | 83.0% | 410 / 529 |
| v4 sampled | 69.0% | 2.8% | 373 / 4,057 | 109 | 86.5% | 580 / 741 |

A level pose has less than 0.2 blocks of vertical separation. Upward means at least 15° above horizontal after the command. On 588 of the 990 v4 upward ticks the policy actively turned farther up, as opposed to preserving an already elevated pitch. For example, in round 50 the client was grounded at equal elevation and about 14 blocks from the human, with its pre-action pitch already at −38.4°. Python reproduced a command to turn up another 3.6°, stop planar movement and tap. This is live evidence of a learned v4 response on those observations, with no evidence of a Java sign error. The data do not establish how often the same observations arise in free-running simulation.

Pursuit was usually active, yet often ineffective against a retreating human. In 2,192 authoritative sampled ticks where the gap was at least six blocks and the human moved away by at least 0.05 blocks along the separation axis, the bot moved inward by more than 0.05 blocks on 1,978 ticks (90%). Combined motion shrank the gap by more than 0.02 projected blocks on only 338 ticks (15%). This includes movement from any cause. During close fights the policies often committed forward and left, and v4 let go of forward more often at distance than v3.

After reaching 3.4 blocks, 187 server-observed excursions crossed four blocks and stayed out of contact for at least 10 ticks. Median duration was 19 ticks (0.95 s), and 113 reached at least six blocks. All 187 eventually returned to 3.4 blocks in the authoritative trace. On 177, the human contributed more than 0.05 blocks/tick of median inward displacement over the last five ticks. On all 187, the bot met that same threshold. These movements are consistent with repeated disengage/re-engage exchanges. The endpoint motion cannot assign intent or separate knockback from voluntary movement. The client-visible trace counts 172 such excursions including one unfinished, illustrating the effect of delayed observation and threshold sampling.

## Before the next training run

1. Freeze v3/v4 as replay and matchup baselines. Benchmark separate 2.6–6, 8, 12 and 16-block starts, with mirrored seats, staggered approach timing, varied facing angles, and independent latency. Keep distance buckets in the results so reliable trading cannot hide a pursuit failure. Retain the old close-range distribution for rehearsal.
2. Build one retreat/re-engage adversary and one opening-critical adversary, then score them separately before mixing. Vary retreat triggers, lateral exits, retreat duration, and whether the opponent actually comes back. For the critical opponent, vary jump onset and follow-up style with grounded controls. Track first damage, range closure while the target continues to flee, time to reacquire after retreat, grounded-target pitch error, taps within reach, and damage on re-entry. Preserve raw win rate, accepted-hit efficiency, and timeouts.
3. Keep Max, Fixed and Combo as separate styles. Keep a held-out Counterstep and new retreat/critical variants for mirrored greedy and sampled evaluation. Compare pass rates with policy and opponent seeds frozen. Keep aim, attack, jump, sprint and movement independently learnable. Avoid mandating strafing, jumping or attack suppression.
4. Add sword blocking as a later held-use/release action after a bounded distance/retreat comparison. Start by checking the existing block timing and local/hit-handler state against controlled cases, then add a block-capable opponent and check attack/use exclusivity and damage. Current policies have no block output, so this session is not an evaluation of learned block-hitting.

Runbook for reproducing the reports from the three preserved captures:

```sh
python3 -B -m diagnostics.combat_analysis recordings/managed-v3-v4 > recordings/managed-v3-v4/analysis.jsonl
out/rl-venv/bin/python -B -m diagnostics.learned_combat_analysis recordings/managed-v3-v4 > recordings/managed-v3-v4/policy-analysis.jsonl
```
