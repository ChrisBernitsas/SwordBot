# Bounded engagement PPO run

This experiment continues from the pinned v3 checkpoint in the [engagement benchmark](RL-ENGAGEMENT-BENCHMARK.md). It keeps the observation encoder, two-action history, checkpoint temperatures, seven independent per-tick action heads, one attack tap, body-yaw picking, sampled PPO and existing terminal, damage and potential rewards. A fresh Adam optimizer at 0.0001 limits update size during this continuation. V4 stays frozen as an evaluation baseline.

Training samples distances at 30% close (2.6–6), 50% approach (7–10), and 20% long (12–16 blocks). Half the close starts rehearse scripted Max or Fixed. The remaining duels mix grounded and critical openers and a retreating rival that temporarily walks after dropping sprint. The mix varies yaw, initial momentum, client phase and independent directional timing, with ceilings of 75 ms RTT in 80% of new-style bouts and 150 ms otherwise. Catchable retreats use a 10–16-client-tick window. Independent final tests shorten that to 6–9 ticks and retain the original full-speed retreat as a comparison. These actions belong to the opponent. The learned policy keeps every movement, jump, sprint, aim and attack choice.

The budget is 1,200 active training seconds, plus development and final evaluation under a 27-minute total cap. Checkpoints and development comparisons occur approximately every three minutes of training, with a final development check after the last completed update. The development score uses sampled primary-band wins, timeouts, damage margin, pursuit, aim recovery and range selectivity. A candidate needs a better development score than initial v3 and must stay within 6.25 percentage points of v3 wins and timeouts on each of Max and Fixed in both modes. If no candidate qualifies, the best trained checkpoint is evaluated for diagnosis and cannot pass the combined gate.

The selected checkpoint and frozen v3/v4 use the same new held-out suite, independent of training and checkpoint selection. Counterstep participates only in that final suite. The combined gate requires all three retention opponents in both modes. Against frozen sampled v3 it also requires at least five points more sustained closure on the alternate retreat, five points fewer out-of-range taps against the openers, no more than two additional mean decisions to aim, opener win rates within the retention tolerance, and opening damage margin within 0.2 HP. Opening damage covers the first accepted hit and the next nine server ticks. The existing benchmark remains the historical comparison. The new suite measures the added catchable-retreat condition with fresh mirrored scenarios.

## Terminal commands

Run from the SwordBot directory. The launcher detaches and leaves raw results, logs and all named checkpoints in `out/engagement-training-v1/`. Use a new `--output` directory for another run.

```sh
out/rl-venv/bin/python -B -m learning.engagement_train start
out/rl-venv/bin/python -B -m learning.engagement_train status
out/rl-venv/bin/python -B -m learning.engagement_train progress
out/rl-venv/bin/python -B -m learning.engagement_train wait
out/rl-venv/bin/python -B -m learning.engagement_train stop
```

The optional `wait` command blocks on the process lock and prints the report after completion. It does not poll. Read `REPORT.md` for the final comparison or `result.json` for every style and distance cell, including knockback and re-entry results. `progress.jsonl` preserves the realized starting mix, learning curve, and PPO diagnostics. A requested stop preserves the last completed PPO update. A smoke run uses `start --smoke --output out/engagement-smoke-example`.

## Completed run

The standalone process finished in about 24 minutes end to end. It collected **4,196,266 server ticks** in **1,199.2 active training seconds** over 686 PPO updates. The realized distance mix was 7,510 close, 12,495 approach and 5,027 long starts (30.0%, 49.9% and 20.1%). Max and Fixed accounted for 3,738 of 25,032 bouts. The selected checkpoint came from update 104, at 635,048 ticks and 181.3 active seconds. Every later checkpoint failed at least one development retention check. The final suite completed 464 duels per policy and mode, for 2,784 blinded evaluations. Original and frozen checkpoint hashes still match.

| Sampled at 7–10 blocks | Frozen v3 | Frozen v4 | Selected v3 continuation |
|---|---:|---:|---:|
| Grounded wins | 20/48 | 23/48 | 19/48 |
| OpeningCrit wins | 15/48 | 12/48 | 20/48 |
| Alternate retreat wins | 46/48 | 33/48 | 41/48 |
| Sustained closure windows | 1/560 | 0/681 | 1/679 |
| Opener taps out of range | 26.3% | 20.1% | 26.6% |
| Mean opener aim recovery | 4.2 decisions | 15.9 decisions | 4.1 decisions |
| Opening damage margin | −0.11 HP | −0.19 HP | −0.21 HP |
| Max / Fixed / Counterstep wins | 45 / 36 / 47 of 48 | 46 / 28 / 45 of 48 | 40 / 35 / 42 of 48 |

Greedy play improved from 6 to 14 Grounded wins and from 10 to 22 OpeningCrit wins. It won more against Max and Fixed (48 and 44, up from 46 and 36) and lost two Counterstep wins (46, down from 48), passing all three greedy retention gates. Greedy out-of-range opener taps increased from 18.8% to 24.2%, and opening damage margin fell from +0.02 HP to −0.25 HP. On the alternate retreat, greedy sustained closures improved from 0/450 to 8/518 windows. The selected sampled policy closed more individual qualifying ticks (104/4,586 versus 67/3,824), but neither sustained closure nor retreat win rate improved. Sampled re-entry damage margin was about −0.05 HP per window for both v3 policies. Median horizontal re-entry wire velocity was 0.882 dealt and 0.883 received for the continuation.

**The combined gate failed.** The selected checkpoint met the sampled aim, opener-win and opening-damage tolerances. It failed the pursuit and attack-selectivity improvement thresholds and the sampled Max and Counterstep retention gates. Later development snapshots showed a tradeoff. At update 686, average sampled out-of-range opener taps on development seeds fell from 27.5% to 14.8%, while sampled Max and Fixed wins fell from 23/24 and 18/24 to 17/24 and 12/24. Those later snapshots were excluded before the held-out suite.

Keep frozen v3 as the sampled baseline. Before spending another training budget, measure the sustained-closure ceiling for a direct sprint pursuer on the alternate retreats. Only one sustained closure occurred in each sampled v3 policy's test, even though the retreat includes a walk interval. This matters both for scenario calibration and for interpreting pursuit gains. A subsequent bounded comparison can test earlier stops and more close-range rehearsal against the current 15% mixture. Keep greedy and sampled gates, and use a fresh final seed set.

The original run, all checkpoints and per-duel results remain in `out/engagement-training-v1/`. The end-to-end smoke check and the regression suite passed. No further training was started.
