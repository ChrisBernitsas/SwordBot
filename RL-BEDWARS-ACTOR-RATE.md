# Configuration D actor learning-rate comparison

This bounded offline comparison continues [the balanced PPO and privileged critic study](RL-BEDWARS-CRITIC-COMPARISON.md). All three arms start from frozen B-73907 and the same independent pretrained critic. The actor Adam rates are 0.00003, 0.000015, and 0.0000075. Critic Adam stays at 0.00003. Balanced minibatch construction, actor and critic architecture, terminal-only reward, gamma 1, GAE .95, and the .03 selective retention term are identical across arms.

Two fresh training seeds, 55261 and 59473, use exactly matched scenario draws at each update. Both sides and equipment conditions match across arms. Each collects 48 complete duels through eight workers. The pre-refresh historical sampling and league shares are unchanged, including 25% current-policy self-play frozen for each rollout. The comparison ends before the first historical refresh. All evaluation seeds are from development-only banks. Actor observations remain client-visible.

## Evaluation and diagnostics

- Each checkpoint endpoint plays the same 576 mirrored scripted cases per mode, including 96 close anchor cases each against Max, Fixed, and Counterstep, and 288 cases crossing starting distance, equipment, latency, and novel or varied scripts. The initial B-73907 is evaluated on the same banks. Intermediate monitors use the fixed 144-case subset in sampled mode.
- Greedy takes the most probable choice per head. Nominal sampled play uses the saved head temperatures. Intermediate play samples after multiplying all saved head temperatures by .55. In direct duels against B-73907, V3 and the approach specialist, rivals are greedy for greedy matches and nominally sampled for both stochastic learner modes. Each direct cell plays 72 mirrored cases, covering both asymmetric RTT orientations. Paired direct comparisons use the same starting assignments and opponent mode as the B-73907 baseline.
- On the 144-case subset, each single-head intervention applies the .55 multiplier only to that head. All other heads continue sampling normally, using common random streams for corresponding duels. This measures the effect of reducing variability in one head under the tested controller and panel. Interacting choices and changed trajectories can produce non-additive effects. Nine exploratory head comparisons warrant caution about marginal intervals.
- Endpoint KL is the exact categorical forward KL from B-73907 on the fixed observation bank. The sum of all successive one-update forward KLs is reported separately, using a fixed 512-observation subset. That path sum measures aggregate update size and is not expected to equal endpoint KL. Calibration uses observed terminal outcomes, and gradient agreement measures the cosine between policy gradients from disjoint halves of the same rollout.

## Reproduce

Run from the rollout worktree. Use a fresh output directory to preserve all checkpoints.

```sh
../SwordBot/out/rl-venv/bin/python -B -m learning.league_actor_lr \
  --probe out/critic-probe-independent-v1 --output out/league-actor-lr-reproduction \
  --updates 250 --seconds 1195
```

## Results

The run completed **250 matched updates per rate and seed in 18m24s**. It collected 72,000 training duels and 7,282,469 simulator ticks, scored 27,432 evaluation bouts, and preserved all 60 checkpoints. Evaluation counts include initial controls, two intermediate panels, direct matches, and the head interventions.

| Actor rate | Greedy panel | Intermediate panel | Nominal sampled panel | Nominal sampled close retention | Nominal sampled crossed panel | Nominal sampled timeouts |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Frozen B-73907 | 84.0% | 84.4% | **86.5%** | **93.1%** | **79.9%** | 0.7% |
| Full, 0.00003 | 82.6% | **86.8%** | 80.9% | 85.8% | 76.0% | 0.9% |
| Half, 0.000015 | 82.3% | 85.8% | 82.6% | 88.2% | 77.1% | 1.0% |
| Quarter, 0.0000075 | 82.8% | 85.2% | **83.3%** | **89.9%** | 76.7% | 0.7% |

The quarter-rate seeds gained +3.8 and +1.0 points over full rate under nominal sampling on the full panel. Both trailed frozen B-73907, by 2.4 and 3.8 points. Nominal sampled armor-disadvantage wins (at least four fewer armor points) were 43.2% for frozen B-73907, 40.5% for full, 44.6% for half, and 40.5% for quarter. This slice had 74 cases per policy. All greedy and intermediate endpoint scripted tests finished, and no direct match timed out. In nominal sampling, the quarter rate finished with a +5.46 HP panel margin, versus +5.98 frozen and +5.06 full rate.

The 144-bout sampled monitors at updates 100 and 200 pooled to 86.1% and 84.0% for full, 80.6% and 84.7% for half, and 86.8% and 85.4% for quarter. The full endpoint bank includes the monitor cases and additional scenarios, so monitor-to-endpoint changes do not isolate learning over time.

### Direct cross-play

Cells show wins–losses in nominal sampled / intermediate / greedy mode. Each frozen baseline cell has 72 bouts. Each rate cell pools 144 bouts.

| Candidate | Versus B-73907 | Versus V3 | Versus approach specialist |
| --- | --- | --- | --- |
| Frozen B-73907 | 36–36 / 38–34 / 36–36 | 36–36 / 38–34 / 40–32 | 32–40 / 38–34 / 32–40 |
| Full | 72–72 / 76–68 / 64–80 | 76–68 / 78–66 / 74–70 | 70–74 / 68–76 / 68–76 |
| Half | 66–78 / 70–74 / 68–76 | 78–66 / 78–66 / 70–74 | 70–74 / 74–70 / 58–86 |
| Quarter | 72–72 / 82–62 / 76–68 | 80–64 / 82–62 / 84–60 | 70–74 / 68–76 / 66–78 |

Across the three direct rivals, quarter beat the initializer's nominal sampled score by +4.6 and +1.9 percentage points on the two seeds. The pooled +3.2-point gain had a paired mirrored-scenario interval of −1.9 to +8.3 points. Its greedy gains were +1.9 and +2.8, with a pooled interval of −0.9 to +6.0. The intermediate quarter-rate actor beat B-73907 directly 82–62, but the intermediate frozen actor's own benchmark against B-73907 was already 38–34. Across rivals, quarter's intermediate gains were +1.9 and 0.0 points. Its direct results show a consistent directional advantage against this panel, particularly V3, with insufficient evidence for a broad improvement over the frozen actor. The approach specialist retained winning records against the quarter-rate endpoints in all three modes.

### Policy updates, calibration and sampling

| Actor rate | Sum of per-update KL, two seeds | Endpoint KL from B-73907, two seeds | Mean gradient cosine | Mean critic RMSE / R² | Training timeouts |
| --- | ---: | ---: | ---: | ---: | ---: |
| Full | .537 / .613 | 1.181 / .182 | −.029 | .625 / .578 | 26/24,000 |
| Half | .204 / .217 | 1.089 / .183 | +.013 | .625 / .576 | 34/24,000 |
| Quarter | .052 / .054 | .210 / .037 | −.010 | .623 / .578 | 28/24,000 |

Learning-rate reduction consistently reduced the size of successive updates. Endpoint drift also depended strongly on seed and was nearly unchanged between full and half in this comparison. Critic calibration remained similar, and mean split-rollout gradient cosine stayed near zero for each rate. The measurement does not establish improved gradient agreement from smaller steps.

On the full-rate actor's 144-case nominal sampled subset, cooling only **sneak** improved both seeds by 8.3 and 9.7 points, and cooling only **forward/backward** improved them by 5.6 and 12.5. Strafe and right-click also improved both full-rate seeds. The quarter-rate actor gained 4.2 points on each seed from cooling only sneak, while the same intervention reduced the initial B-73907 score by 5.6 points on this subset. Cooling only sprint reduced half-rate wins on both seeds (−8.3 and −2.8). Pitch carried much of the larger endpoint KL on seed 55261, but cooling pitch alone did not consistently recover sampled wins. Cooling only attack increased taps for all three rates without a consistent win-rate gain. These were exploratory interventions on a modest fixed panel. Their effects vary by checkpoint and cannot be added to account for the all-head temperature change.

Quarter rate is the best retention-first setting tested, with a small, same-direction head-to-head edge on the two seeds and a measurable remaining loss on the nominal sampled scripted panel. Full rate with intermediate inference was strongest on the scripted panel, and did not improve its intermediate direct score over the corresponding frozen baseline. I would retain frozen B-73907 as the reference and hold off on scaling. A further decision would need a larger independent direct panel with particular attention to the approach matchup, and reproducible sampled retention.

All 190 tests passed. Local artifacts are in `out/league-actor-lr-v1`, including the matched scenario logs, stored checkpoint and critic optimizer states, diagnostic KL and calibration, all inference evaluations, and the paired report in `results.txt`. Existing models were preserved and the final promotion holdout remains sealed.
