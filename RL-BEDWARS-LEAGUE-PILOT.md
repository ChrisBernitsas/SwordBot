# Matched terminal-reward league pilot

## Design

Both arms used the same frozen-V3 transplant, expanded independent controls, body-yaw targeting, one attack tap per decision, terminal reward of +1 for a win and −1 for a loss or timeout, and discount 1. There was no damage shaping, distillation, enchantment, or simulator physics change.

| Arm | Scripted | Current policy | Historical | Close rehearsal |
| --- | --- | --- | --- | --- |
| A | 60% | 0% | 20% | 20% |
| B | 35% | 25% | 20% | 20% |

The training seeds were 61011 and 63377. Within each seed, both arms consumed the same duel seeds, starting conditions, player seats, equipment, and directional RTTs. B replaced exactly 12 of A’s scripted duels per update with its own current-policy opponent. The other 36 duels kept the same rival definitions. Historical and rehearsal quotas were balanced every five updates. Both roles drew armor, weapons and health independently from the same distributions, every update assigned 24 duels per learner seat, and the shared planning check verified realized armor points, weapons and HP. Budgets matched in complete duels and PPO updates. Realized server ticks and decisions can differ because policies end duels at different times.

The eight-worker collector sent a fixed policy snapshot per update. A current-policy opponent used that detached model and its own observation history and sampling stream throughout the bout. The learner used its separate per-duel stream. Both received only their own client observation and independently chose the existing controls. Only the learner trajectory enters PPO. Historical opponents were frozen V3 and the archived approach specialist `checkpoint-008254.pt` at 36M ticks, verified by SHA-256.

## Evaluation

The pilot-specific bank contained 768 crossed duels and 288 full-diamond close anchors per policy and inference mode. The crossed bank mirrored seats and covered three ranges, four ordered armor assignments and four directional RTT regimes. It included legacy Max and Fixed, BlockTrade, three pilot-only scripted combinations, and both archived learned policies. The close anchors used 96 bouts each against Max, Fixed and Counterstep. The pilot scripted combinations were WideCounter, AirReentry and PatientBlock. The final promotion bank and its dedicated novel matchups remain unused.

Both participants used greedy inference in greedy learned-versus-learned evaluations and independently sampled in sampled evaluations. Each A checkpoint also faced both B checkpoints directly on 96 additional mirrored bouts per pair and mode. A fixed monitoring subset provided a comparable development curve across intermediate and final checkpoints. The final points were selected by the shared training budget.

Behavior measurements combine selected key states, actual post-client-tick blocking and sprint states, takeoffs, wire requests, and accepted server hits. Taps per second use nominal 20 Hz client decision time. Concurrent attack and held use indicates input overlap. This counter alone cannot establish a successful block-hit or whether the policy intentionally used a technique.

## Results

Runtime **863.6 s**. Each arm completed **350 updates × 48 duels**. Training comprised 6,892,902 simulator ticks and 67,200 duels. The final and baseline development panels each used 1,056 bouts per policy and mode.

| Policy | Mode | Wins | Timeouts | Mean return | Mean ticks | HP margin |
| --- | --- | --- | --- | --- | --- | --- |
| FrozenV3 | greedy | 730/1056 (69.1%) | 0 (0.00%) | +0.383 | 112.7 | +3.10 |
| FrozenV3 | sampled | 692/1056 (65.5%) | 12 (1.14%) | +0.311 | 144.2 | +2.82 |
| Initial | greedy | 730/1056 (69.1%) | 0 (0.00%) | +0.383 | 112.7 | +3.10 |
| Initial | sampled | 648/1056 (61.4%) | 20 (1.89%) | +0.227 | 158.6 | +1.67 |
| A-61011 | greedy | 710/1056 (67.2%) | 0 (0.00%) | +0.345 | 112.2 | +2.22 |
| A-61011 | sampled | 650/1056 (61.6%) | 16 (1.52%) | +0.231 | 157.3 | +1.66 |
| B-61011 | greedy | 710/1056 (67.2%) | 0 (0.00%) | +0.345 | 113.7 | +2.36 |
| B-61011 | sampled | 668/1056 (63.3%) | 16 (1.52%) | +0.265 | 158.6 | +1.87 |
| A-63377 | greedy | 642/1056 (60.8%) | 0 (0.00%) | +0.216 | 116.8 | +1.43 |
| A-63377 | sampled | 578/1056 (54.7%) | 24 (2.27%) | +0.095 | 160.1 | +0.68 |
| B-63377 | greedy | 704/1056 (66.7%) | 0 (0.00%) | +0.333 | 100.3 | +2.94 |
| B-63377 | sampled | 664/1056 (62.9%) | 18 (1.70%) | +0.258 | 154.0 | +1.91 |
| A | greedy | 1352/2112 (64.0%) | 0 (0.00%) | +0.280 | 114.5 | +1.83 |
| A | sampled | 1228/2112 (58.1%) | 40 (1.89%) | +0.163 | 158.7 | +1.17 |
| B | greedy | 1414/2112 (67.0%) | 0 (0.00%) | +0.339 | 107.0 | +2.65 |
| B | sampled | 1332/2112 (63.1%) | 34 (1.61%) | +0.261 | 156.3 | +1.89 |

| Scripted and archived opponents | Bouts per policy seed/mode | V3 greedy / sampled | A greedy / sampled | B greedy / sampled |
| --- | --- | --- | --- | --- |
| AirReentry | 96 | 64.6% / 39.6% | 61.5% / 39.6% | 64.6% / 41.7% |
| BlockTrade | 96 | 56.2% / 50.0% | 47.9% / 36.5% | 51.0% / 43.8% |
| Fixed | 96 | 66.7% / 64.6% | 63.5% / 64.6% | 62.5% / 63.5% |
| FrozenApproach | 96 | 50.0% / 43.8% | 46.9% / 42.7% | 44.8% / 44.8% |
| FrozenV3 | 96 | 58.3% / 58.3% | 56.2% / 52.1% | 54.2% / 54.2% |
| Max | 96 | 66.7% / 66.7% | 63.5% / 58.3% | 67.7% / 63.5% |
| PatientBlock | 96 | 77.1% / 87.5% | 75.0% / 87.5% | 72.9% / 86.5% |
| WideCounter | 96 | 58.3% / 52.1% | 56.2% / 45.8% | 62.5% / 43.8% |

| Full-diamond close anchors | Bouts per policy seed/mode | V3 greedy / sampled | A greedy / sampled | B greedy / sampled |
| --- | --- | --- | --- | --- |
| Counterstep | 96 | 100.0% / 93.8% | 82.3% / 82.3% | 91.7% / 88.5% |
| Fixed | 96 | 66.7% / 75.0% | 66.7% / 67.7% | 67.7% / 74.0% |
| Max | 96 | 95.8% / 89.6% | 84.4% / 62.5% | 96.9% / 89.6% |
| all | 288 | 87.5% / 86.1% | 77.8% / 70.8% | 85.4% / 84.0% |

| Starting distance | Bouts per policy seed/mode | V3 greedy / sampled | A greedy / sampled | B greedy / sampled |
| --- | --- | --- | --- | --- |
| approach | 256 | 66.4% / 60.9% | 65.2% / 55.9% | 66.0% / 57.0% |
| close | 256 | 58.6% / 53.9% | 52.0% / 53.1% | 53.9% / 53.5% |
| long | 256 | 61.7% / 58.6% | 59.4% / 51.2% | 60.2% / 55.1% |

| Learner/rival kit | Bouts per policy seed/mode | V3 greedy / sampled | A greedy / sampled | B greedy / sampled |
| --- | --- | --- | --- | --- |
| diamond/diamond | 192 | 74.0% / 65.6% | 67.7% / 52.6% | 70.3% / 58.9% |
| diamond/mixed | 192 | 99.0% / 100.0% | 100.0% / 99.5% | 100.0% / 98.4% |
| mixed/diamond | 192 | 7.3% / 9.4% | 5.2% / 10.4% | 6.2% / 8.3% |
| mixed/mixed | 192 | 68.8% / 56.2% | 62.5% / 51.0% | 63.5% / 55.2% |

| Directional RTT | Bouts per policy seed/mode | V3 greedy / sampled | A greedy / sampled | B greedy / sampled |
| --- | --- | --- | --- | --- |
| both elevated | 192 | 67.7% / 56.2% | 58.3% / 54.2% | 58.3% / 59.9% |
| both low | 192 | 59.4% / 56.2% | 57.3% / 51.0% | 57.8% / 53.1% |
| learner high | 192 | 60.4% / 58.3% | 60.4% / 53.1% | 62.5% / 53.6% |
| learner low | 192 | 61.5% / 60.4% | 59.4% / 55.2% | 61.5% / 54.2% |

| Measured equipment deficit | Bouts per policy seed/mode | V3 greedy / sampled | A greedy / sampled | B greedy / sampled |
| --- | --- | --- | --- | --- |
| armor deficit ≥6 | 196 | 8.2% / 11.2% | 6.1% / 11.2% | 7.1% / 8.7% |
| armor deficit ≥6 and weaker sword | 76 | 0.0% / 5.3% | 2.6% / 6.6% | 0.0% / 1.3% |

| Direct candidate pairing | Mode | A wins | B wins | Timeouts | A HP margin |
| --- | --- | --- | --- | --- | --- |
| A-61011 vs B-61011 | greedy | 40 | 56 | 0 | -0.42 |
| A-61011 vs B-61011 | sampled | 44 | 50 | 2 | -0.77 |
| A-61011 vs B-63377 | greedy | 44 | 52 | 0 | -0.81 |
| A-61011 vs B-63377 | sampled | 40 | 54 | 2 | -1.74 |
| A-63377 vs B-61011 | greedy | 40 | 56 | 0 | -0.73 |
| A-63377 vs B-61011 | sampled | 34 | 58 | 4 | -2.50 |
| A-63377 vs B-63377 | greedy | 38 | 58 | 0 | -1.33 |
| A-63377 vs B-63377 | sampled | 34 | 60 | 2 | -2.52 |
| all A vs all B | greedy | 162 | 222 | 0 | -0.82 |
| all A vs all B | sampled | 152 | 222 | 10 | -1.88 |

| Monitored update | A greedy / sampled | B greedy / sampled |
| --- | --- | --- |
| 0 | 70.8% / 60.4% | 70.8% / 60.4% |
| 100 | 67.2% / 57.8% | 67.2% / 60.4% |
| 200 | 66.1% / 64.6% | 70.8% / 64.6% |
| 350 | 64.1% / 57.3% | 64.6% / 63.5% |

| Sampled control by learner | Block ticks | Sprint jumps/duel | Left / right input | Taps/s | Mean tap gap, ticks | Requests/tap | Criticals/hit |
| --- | --- | --- | --- | --- | --- | --- | --- |
| FrozenV3 | 0.0% | 3.44 | 95.8% / 0.5% | 16.8 | 1.19 | 36.7% | 28.1% |
| Initial | 6.8% | 3.63 | 95.7% / 0.5% | 16.9 | 1.18 | 29.1% | 24.8% |
| A | 2.9% | 3.85 | 92.6% / 0.7% | 13.3 | 1.49 | 26.3% | 23.2% |
| B | 3.2% | 3.68 | 93.9% / 0.8% | 14.5 | 1.37 | 30.5% | 22.8% |

- Greedy overall: B minus A +2.9 points (seed differences +0.0, +5.9; 95% paired evaluation interval +0.8 to +5.2).
- Greedy novel: B minus A +2.4 points (seed differences -4.2, +9.0; 95% paired evaluation interval -1.0 to +5.9).
- Greedy close anchors: B minus A +7.6 points (seed differences +4.9, +10.4; 95% paired evaluation interval +2.4 to +12.8).
- Greedy mixed vs diamond: B minus A +1.0 points (seed differences +1.0, +1.0; 95% paired evaluation interval -2.6 to +5.2).
- Sampled overall: B minus A +4.9 points (seed differences +1.7, +8.1; 95% paired evaluation interval +2.3 to +7.6).
- Sampled novel: B minus A -0.3 points (seed differences -3.5, +2.8; 95% paired evaluation interval -5.2 to +4.2).
- Sampled close anchors: B minus A +13.2 points (seed differences +8.3, +18.1; 95% paired evaluation interval +6.9 to +19.4).
- Sampled mixed vs diamond: B minus A -2.1 points (seed differences -4.2, +0.0; 95% paired evaluation interval -6.8 to +2.1).

Intervals resample mirrored evaluation seeds, conditional on the two training seeds. See `strata.csv` for outcomes and actions by group, seed, mode and 50-update training window.

## Interpretation and next step

- **Current-policy self-play made this short curriculum more competitive.** B won all four A-versus-B seed pairings in both inference modes and won 222 of 384 bouts in each mode overall. Both B seeds finished near 63% sampled wins on the development panel, while A ranged from 54.7% to 61.6%. B finished 1.7 points above the sampled V3 transplant and 2.5 points below original sampled V3. These two training seeds establish promising replication within this pilot.
- **The strongest transfer was retention.** Sampled close anchors improved by 13.2 points versus A and finished 2.1 points below original V3. B matched sampled V3 on Max, was within 1.0 point on Fixed, and was 5.2 points lower on Counterstep. B recorded 54.2% against frozen V3 and 44.8% against the archived approach specialist in sampled direct matchups. Its novel-script gain was mixed: +2.4 points greedy and −0.3 points sampled relative to A. The larger sampled gain was concentrated in retention and familiar opponents.
- **Equipment disadvantage remains a failure mode.** B won 32/384 sampled mixed-versus-diamond bouts and 2/152 when it also had a weaker sword and at least six fewer armor points, versus 40/384 and 10/152 for A. The paired interval for mixed-versus-diamond spans zero. On the mixed-versus-diamond near and 7–10-block slices B won 10/128 each, with zero timeouts and mean damage margins of −9.55 and −8.50 HP. These results describe failure to win the trades, with no evidence of a timeout-driven failure in those slices.
- **Observed action changes were mainly cadence and reduced use.** B requested 14.5 taps per nominal second versus 16.9 initially, and attack requests rose from 29.1% to 30.5% of taps. Median first accepted own hit moved from tick 18 to 17. Actual blocking fell from 6.8% to 3.2% of client ticks, and same-decision held-use plus attack fell from 7.14 to 2.76 per duel. Greedy policies logged zero block ticks. Sprint jumps were roughly flat at 3.63 versus 3.68 per sampled duel. Left input still dominated at 93.9% of B’s decisions, and criticals fell from 24.8% to 22.8% of accepted hits. The counters support changed action frequencies. They provide limited evidence about whether blocking, sprint resets, or criticals were intentional techniques.
- **Stability was better than A on the sampled monitoring curve.** Both reached 64.6% at update 200. At update 350, B held 63.5% and A fell to 57.3% on those same scenarios. B’s greedy peak at update 200 did not persist. Training timeouts were 72/33,600 for A and 109/33,600 for B, including 67/8,400 in B’s self-play bouts. The report includes all final checkpoints and the monitoring curve. No checkpoint was promoted.

Use B at the same 25% self-play share as the next bounded comparison baseline. Replicate on fresh training seeds. Compare a version with an independently balanced disadvantaged-equipment rehearsal stratum against the present mixture, keeping the same total rehearsal share and randomized opponent family, distance and RTT within each kit stratum. Evaluate fresh crossed development seeds and separate the mixed-versus-diamond and weaker-sword results from aggregate retention. Keep sampled Counterstep and the weakest novel matchup visible. A longer run is premature until those slices improve without another loss of sampled close strength. The promotion holdout remains reserved for a single frozen candidate.

All 176 tests passed. The completed run retained 29 models including the common initialization and seven checkpoints for each arm/seed pair. Both archived reference hashes matched after the run.

The [fresh-seed equipment pilot](RL-BEDWARS-LEAGUE-EQUIPMENT.md) followed this experiment with a severity-stratified comparison and an expanded cross-play matrix.

## Reproduce

```sh
cd "$HOME/Desktop/Bedwars AI/SwordBot-rollout-mp"
../SwordBot/out/rl-venv/bin/python -B -m learning.bedwars_league \
  --output out/bedwars-league-pilot-reproduction
PATH="../SwordBot/out/rl-venv/bin:$PATH" bash test.sh
```

The first baseline evaluation stopped before any PPO updates because the new telemetry expected a right-click value from the legacy V3 action path. The fixed run is `out/bedwars-league-pilot-v2`. The legacy-action regression verifies this path. The run directory preserves the manifest, snapshots, per-duel outcomes and behavior counters, and evaluation tables. With both the directory and its sibling log in place, run `python3 out/bedwars-league-pilot-v2/summarize.py` to regenerate the tables.
