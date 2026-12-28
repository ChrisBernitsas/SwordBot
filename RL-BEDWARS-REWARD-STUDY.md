# Matched Bedwars reward comparison

## Design

A uses terminal reward only. B adds the server-tick change in a damage potential equal to 0.08 times the current damage margin divided by combined starting health. Both use discount 1 and pay +1 on a win and −1 on a loss or timeout. The potential is zero at reset and at termination. Each change is the next potential minus the previous one, so summing a complete trajectory leaves the same terminal objective for both arms. The real-scheduler timeout regression deals positive damage before timing out and verifies that the accumulated positive potential is removed. Reward on each server tick is credited to the latest learner decision. Both the simulator return and the sum of PPO's per-decision rewards were checked for every training duel.

Both arms start from the same V3 transplant with the existing expanded-action exploration profile. The 36M approach specialist and frozen V3 are historical opponents. Each of two training seeds uses identical ordered scenarios across A and B. Every update consumes eight complete six-bout cohorts using eight rollout workers and one fixed snapshot. Equal update and episode counts control scenario exposures. Realized ticks and PPO chunk counts can diverge with duel length. The optimizer, entropy coefficient, GAE, inputs, body-yaw targeting, and single-tap limit are shared. Distillation and enchantments are disabled. Potential shaping can affect learning through approximate value estimates and GAE even though the complete-duel objective is unchanged.

Development evaluation scored the final budget-matched checkpoints in both modes on 456 bouts per mode. It used mirrored role assignments, the 384-bout crossed panel, 48 conventional close-range anchors, and 24 historical bouts. The independent promotion bank was left unused. There was no intermediate checkpoint selection. Greedy V3 and the expanded initialization agreed across the panel. Sampled initialization adds two exploratory heads and consumes a different per-duel uniform sequence from original V3, so frozen V3 and the expanded initialization are shown separately.

## Results

Each arm completed **100 updates × 48 duels**. All per-duel objective returns agreed with the terminal reward to within 2.2e-16. The crossed slices exclude the historical bouts and close anchors so each armor, distance and latency slice stays balanced.

| Training arm | Wins | Timeouts | Actual return | Mean ticks | HP margin | Total ticks |
| --- | --- | --- | --- | --- | --- | --- |
| A-8403 | 51.0% | 17 (0.35%) | +0.020 | 102.7 | -0.18 | 492,833 |
| B-8403 | 50.8% | 14 (0.29%) | +0.015 | 101.6 | -0.15 | 487,597 |
| A-21037 | 50.5% | 11 (0.23%) | +0.011 | 100.5 | -0.09 | 482,411 |
| B-21037 | 52.1% | 11 (0.23%) | +0.042 | 100.3 | +0.08 | 481,353 |

| Development policy | Mode | Wins | Timeouts | Actual return | Mean ticks | HP margin |
| --- | --- | --- | --- | --- | --- | --- |
| FrozenV3 | greedy | 282/456 (61.8%) | 0 (0.0%) | +0.237 | 94.0 | +2.62 |
| FrozenV3 | sampled | 282/456 (61.8%) | 0 (0.0%) | +0.237 | 115.9 | +1.98 |
| Initial | greedy | 282/456 (61.8%) | 0 (0.0%) | +0.237 | 94.0 | +2.62 |
| Initial | sampled | 256/456 (56.1%) | 0 (0.0%) | +0.123 | 128.3 | +0.88 |
| A-8403 | greedy | 274/456 (60.1%) | 0 (0.0%) | +0.202 | 98.9 | +1.84 |
| A-8403 | sampled | 244/456 (53.5%) | 0 (0.0%) | +0.070 | 132.2 | +0.39 |
| B-8403 | greedy | 288/456 (63.2%) | 0 (0.0%) | +0.263 | 100.5 | +2.26 |
| B-8403 | sampled | 264/456 (57.9%) | 0 (0.0%) | +0.158 | 126.9 | +1.21 |
| A-21037 | greedy | 272/456 (59.6%) | 0 (0.0%) | +0.193 | 93.9 | +1.97 |
| A-21037 | sampled | 272/456 (59.6%) | 0 (0.0%) | +0.193 | 124.4 | +1.18 |
| B-21037 | greedy | 270/456 (59.2%) | 0 (0.0%) | +0.184 | 92.7 | +2.07 |
| B-21037 | sampled | 260/456 (57.0%) | 0 (0.0%) | +0.140 | 126.6 | +1.03 |

| Crossed slice or opponent | Bouts per seed/mode | V3 greedy / sampled | A greedy / sampled | B greedy / sampled |
| --- | --- | --- | --- | --- |
| distance · approach | 128 | 60.9% / 59.4% | 56.2% / 54.7% | 58.6% / 58.6% |
| distance · close | 128 | 56.2% / 54.7% | 58.6% / 53.9% | 61.7% / 52.3% |
| distance · long | 128 | 64.1% / 60.9% | 60.2% / 57.0% | 59.4% / 55.5% |
| armor · diamond/diamond | 96 | 64.6% / 62.5% | 63.5% / 59.4% | 64.6% / 57.3% |
| armor · diamond/mixed | 96 | 100.0% / 100.0% | 96.9% / 96.9% | 97.9% / 96.9% |
| armor · mixed/diamond | 96 | 12.5% / 8.3% | 7.3% / 9.4% | 9.4% / 9.4% |
| armor · mixed/mixed | 96 | 64.6% / 62.5% | 65.6% / 55.2% | 67.7% / 58.3% |
| latency · both elevated | 96 | 64.6% / 62.5% | 63.5% / 63.5% | 67.7% / 62.5% |
| latency · both low | 96 | 45.8% / 45.8% | 44.8% / 45.8% | 46.9% / 45.8% |
| latency · learner high | 96 | 64.6% / 58.3% | 59.4% / 56.2% | 60.4% / 58.3% |
| latency · learner low | 96 | 66.7% / 66.7% | 65.6% / 55.2% | 64.6% / 55.2% |
| opponent · BlockTrade | 96 | 58.3% / 47.9% | 51.0% / 41.7% | 49.0% / 40.6% |
| opponent · Counterstep | 16 | 100.0% / 100.0% | 100.0% / 100.0% | 100.0% / 81.2% |
| opponent · Fixed | 112 | 55.4% / 69.6% | 59.8% / 62.5% | 62.5% / 60.7% |
| opponent · FrozenApproach | 12 | 66.7% / 50.0% | 50.0% / 41.7% | 50.0% / 58.3% |
| opponent · FrozenV3 | 12 | 16.7% / 33.3% | 16.7% / 33.3% | 25.0% / 25.0% |
| opponent · Max | 112 | 75.0% / 71.4% | 71.4% / 65.2% | 71.4% / 73.2% |
| opponent · Reset | 96 | 56.2% / 54.2% | 55.2% / 52.1% | 59.4% / 52.1% |

### Full-diamond close-range retention

| Anchor | Bouts per seed/mode | V3 greedy / sampled | A greedy / sampled | B greedy / sampled |
| --- | --- | --- | --- | --- |
| Max | 16 | 100.0% / 100.0% | 93.8% / 68.8% | 100.0% / 87.5% |
| Fixed | 16 | 50.0% / 100.0% | 62.5% / 62.5% | 50.0% / 75.0% |
| Counterstep | 16 | 100.0% / 100.0% | 100.0% / 100.0% | 100.0% / 81.2% |
| all | 48 | 83.3% / 100.0% | 85.4% / 77.1% | 83.3% / 81.2% |

- Greedy B minus A was +1.3 points. The 95% paired development-seed interval was -1.8 to +4.6 points.
- Sampled B minus A was +0.9 points. The 95% paired development-seed interval was -2.7 to +4.4 points.

The intervals resample complete mirrored evaluation seeds and condition on the two trained model pairs. They do not estimate variation across new training seeds. The full `strata.csv` includes objective returns, timeouts, lengths and damage for each slice, as well as 20-update training curves.

The eight-worker comparison finished in **3 minutes 53 seconds**, including **1,944,194 training ticks** and all 5,472 development duels. All 53 training timeouts had nonzero final damage margins, including 25 under B. Their actual return was −1 within floating-point precision. No development timeout occurred. The on-policy training win rates improved from the first 20 updates to the last 20 for all four arms, from 48.3–49.3% to 51.9–57.0%. Those windows contain different training scenarios. Development results provide the matched endpoint comparison.

B helped on seed 8403 by 3.1 greedy and 4.4 sampled percentage points, and lost 0.4 greedy and 2.6 sampled points on seed 21037. In the crossed panel, B gained 3.9 sampled points on 7–10-block starts versus A and gave up 1.6 points on long starts. Both arms struggled from mixed armor into full diamond, and neither closed the sampled gap to V3 against BlockTrade. There was no broad latency-related gain. The closest matchups and individual historical opponents have small samples. The crossed aggregate is a better indicator than a single 12- or 16-bout slice.

Both arms retained much of the greedy close-range performance and regressed in sampled close-range retention. B improved the sampled Max and Fixed anchors versus A, and lost six of 32 pooled Counterstep anchors. Both sampled aggregates fell below the frozen V3 anchor result of 48/48. Keep A as the league reward baseline because the advantage for B was small, changed sign across training seeds, and left a retention gap. No checkpoint is promoted. The absence of a timeout problem in this short run does not establish that longer runs or current-policy self-play will avoid stalling.

## First league experiment

The [matched league pilot](RL-BEDWARS-LEAGUE-PILOT.md) evaluates this mixture on an independent development bank.

Run a small matched league pilot after review. Compare **25% sampled current-policy self-play, 20% historical, 35% scripted, and 20% close rehearsal** against a control that assigns the current-policy share to scripts. Start each arm from the same V3 transplant. Keep reward A, the expanded actions, scenario randomization, and PPO settings fixed. Within each PPO update, use an immutable rollout snapshot for both the learner and its current-policy rival. Score learner trajectories with independent per-duel random streams and swap seats between matched scenarios. Treat a timeout as a failure from either seat.

Split the historical share between frozen V3, the distinct 36M approach specialist, and an older league snapshot once available. Keep the two original references permanently in the pool. Keep armor, sword, health and latency draws independent of opponent family. Use the known scripts for diversity and preserve separate close Max/Fixed rehearsal across kits. Leave distillation out so the added current-policy share is the variable under test.

For the first pilot, use two matched training seeds and authorize at most 30 minutes total. Save common-budget checkpoints and run the development bank plus at least 128 paired bouts per important sampled and greedy close matchup before drawing retention conclusions. Check for timeout drift by armor and range, sampled Counterstep and BlockTrade retention, and performance across opponents before increasing league share. Continue through an isolated weak checkpoint if progress continues. Use the sealed final suite only after choosing and freezing a candidate, and judge promotion against predefined retention and generalization thresholds.

## Reproduce

```sh
cd "$HOME/Desktop/Bedwars AI/SwordBot-rollout-mp"
../SwordBot/out/rl-venv/bin/python -B -m learning.bedwars_reward_study \
  --output out/bedwars-reward-study-reproduction
PATH="../SwordBot/out/rl-venv/bin:$PATH" bash test.sh
```

The completed session is in `out/bedwars-reward-study-v1`. It contains the manifest, initial policy, checkpoint weights and optimizer states, per-duel training and evaluation logs, and the stratified metrics. Run `python3 out/bedwars-reward-study-v1/summarize.py` to rebuild the tables from the saved logs. The launcher requires a fresh output directory. It verifies both frozen reference hashes before collecting trajectories.
