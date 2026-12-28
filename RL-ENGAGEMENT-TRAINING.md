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
