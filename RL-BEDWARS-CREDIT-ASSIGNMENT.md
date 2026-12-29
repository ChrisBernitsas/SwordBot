# Matched league credit-assignment comparison

This follows the [archived-opponent A/B replication](RL-BEDWARS-AB-REPLICATION.md). All arms use the independent feed-forward actor, initialized from the frozen quarter-rate D checkpoint at seed 55261. The privileged critic is initialized from the same independently fitted health-and-time model. Selective retention uses frozen B-73907. Actor and critic optimizers, balanced decision minibatches, PPO clipping, entropy, full action schema, terminal-only reward and the opponent mixture are identical across arms.

| Condition | Actor advantage | Critic target |
| --- | --- | --- |
| A | GAE λ=.95 | GAE λ=.95 plus the rollout value |
| B | GAE λ=.99 | Same as A |
| C | Undiscounted Monte Carlo return minus the rollout value | Same as A |

Gamma remains 1. Actor advantages are standardized separately on each rollout after their raw statistics are recorded. The value target is derived independently using λ=.95 in all arms. Thus C removes the actor's bootstrap while retaining a baseline from the independently trained critic. All terminal outcomes, including timeouts, use the same reward as the existing league. Tests verify that switching the actor estimator on identical episodes leaves the critic target tensor exactly equal.

Three fresh training seeds, 140273, 167519 and 192743, use verified matched scenario and role streams. Each update collects 48 complete duels with eight workers. The episode counts are identical across arms, and differing fight lengths can change decision counts. Current self-play remains at 25% and uses the same frozen policy snapshot within each update. The five evaluation rivals are B-73907, V3, the approach specialist, independent A-71437 and recurrent autoregressive D-69161. The latter two stay outside the training sampler. The completed run uses a fixed subset of 96 fresh mirrored duels per rival, role and inference mode with reciprocal roles. The scripted secondary panel includes 288 cases with 144 close retention cases. The direct panel retains all four RTT layouts. The smaller scripted panel retains the low symmetrical and learner-higher-RTT layouts, plus the close anchor latency distribution. The promotion holdout is separate.

Comparison focuses on nominal sampled direct gains against the same opponents and the frozen initializer. Greedy play, close retention, uneven-equipment cases and timeouts are secondary. Intervals resample scenario seeds holding the three training seeds fixed. Learning curves use a fixed midpoint subset with the same cases recoverable at initialization and completion.

## Advantage diagnostics

The on-policy diagnostics record unnormalized actor advantage variance for every update. Horizon slices group decisions by the actual client decisions remaining to the endpoint, under 20, 20–59 and at least 60. These outcome-dependent labels are for analysis only. Gradient agreement is the cosine between policy-only gradients from two disjoint halves of a rollout, split by whole duel using the episode seeds. It uses the standardized advantage and excludes auxiliary losses. It is a finite-sample direction check. It does not estimate the true policy gradient.

A separate four-batch probe estimates all three versions on identical untouched frozen-actor bouts and the same initial critic. This isolates the estimator from adaptation and visited-state differences. The on-policy measurements instead describe what each learner experiences during training.

## Budget recovery and reproduction

The initial attempt produced a completed frozen initializer panel and the four diagnostic probes, but its wall-time forecast reserved the remaining budget before any optimizer updates. It then began repeating untrained endpoint evaluations. I interrupted it, preserved its outputs, and verified that its training log was empty. The completed run reused the frozen controls for the smaller fixed bank and reserved 640 seconds for endpoint evaluation. The smaller panel was fixed before any contender was trained. The restart's deadline was computed from the original experiment start to preserve the shared 25-minute cap.

From the rollout worktree, use the preserved controls and a fresh output directory.

```sh
../SwordBot/out/rl-venv/bin/python -B -m learning.league_architecture_pilot \
  --credit-assignment --reuse-credit-baseline out/league-credit-assignment-v1 \
  --probe out/critic-probe-independent-v1 --output out/league-credit-assignment-reproduction \
  --updates 100 --seconds 1050
```

## Competitive results

All nine runs reached **84 matched updates**, with 36,288 training duels and 3,643,225 server ticks. The full experiment took **19m36s** from the original launch through the recovered run and frozen midpoint evaluation. The completed study scored **34,896 evaluation bouts** and saved **81 contender checkpoints**. The first attempt's untrained evaluations and checkpoints remain separately preserved. The wall-time reserve ended collection before the 100-update safety ceiling. Per inference mode, the initializer played 960 reciprocal direct duels, and each condition pooled 2,880 across its three seeds. Scripted figures below are raw wins per bout. Direct score gives half credit for timeouts in evaluation only.

| Estimator | Sampled direct | Greedy direct | Sampled scripted wins | Greedy scripted wins | Sampled close retention | Greedy close retention |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Frozen initializer | 48.12% | 50.42% | 86.81% | 91.67% | 81.94% | 90.28% |
| A · GAE .95 | **50.90%** | 50.62% | 86.57% | 90.97% | 82.41% | 89.35% |
| B · GAE .99 | 50.14% | **51.18%** | 88.43% | 91.67% | 85.19% | 89.35% |
| C · Monte Carlo | 50.21% | 50.00% | 88.19% | 91.44% | 85.19% | 89.35% |

Relative to the frozen initializer, sampled direct scores gained **2.78 points for A** (paired 95% range +1.18 to +4.58), **2.01 for B** (−0.10 to +4.58), and **2.08 for C** (+0.52 to +3.85). A's gains were +3.65, +2.29 and +2.40 across the three seeds. B minus A was **−0.76 points** (−2.74 to +1.25), with two seeds below A. C minus A was **−0.69 points** (−1.94 to +0.59), with all seeds below A. The greedy advantage of B over A was +0.56 points (−0.90 to +1.88). All intervals are conditional on the chosen starting checkpoint and three training seeds.

| Archived rival | Frozen sampled / greedy | A sampled / greedy | B sampled / greedy | C sampled / greedy |
| --- | ---: | ---: | ---: | ---: |
| B-73907 | 49.48 / 52.08 | 51.39 / 51.39 | 50.87 / 50.35 | 49.83 / 50.00 |
| Frozen V3 | 51.04 / 53.12 | 51.74 / 52.43 | 51.22 / 51.74 | 51.91 / 53.47 |
| Approach specialist | 44.79 / 45.83 | 49.65 / 46.53 | 51.56 / 48.96 | 48.96 / 47.57 |
| Prior independent A-71437 | 46.88 / 50.00 | 50.00 / 52.08 | 47.92 / 52.43 | 49.65 / 47.57 |
| Prior recurrent AR D-69161 | 48.44 / 51.04 | 51.74 / 50.69 | 49.13 / 52.43 | 50.69 / 51.39 |

B's larger sampled gain against the approach specialist coincided with weaker results against both opponents absent from training. On those two rivals pooled, A improved over the frozen initializer by 3.21 sampled points (+0.35 to +6.34). B trailed A by 2.34 (−6.25 to +1.48) and C trailed A by 0.69 (−3.56 to +1.91). The changes are matchup-specific. A is the strongest control for a first multi-lineage comparison at this budget.

### Matched direct learning curves

These scores compare exactly the same subset at every checkpoint. It contains 48 mirrored cases per rival and policy role. Each condition has 1,440 bouts per inference mode at updates 50 and 84. The frozen initializer plays the same 480 assignments once. Nominal sampled and greedy scores use the same rival set.

| Actor estimator | Sampled 0 → 50 → 84 | Greedy 0 → 50 → 84 |
| --- | --- | --- |
| A · GAE .95 | 49.17% → 52.50% → 51.53% | 50.83% → 49.58% → 51.11% |
| B · GAE .99 | 49.17% → 51.11% → 50.56% | 50.83% → 49.72% → 51.11% |
| C · Monte Carlo | 49.17% → 51.60% → 52.15% | 50.83% → 49.31% → 50.56% |

Monte Carlo had the strongest final sampled number on this subset. The full endpoint bank favored A. None of the arms had a consistent rise across both inference modes. Training win rates from changing self-play matchups and the non-subset endpoint results are preserved separately from these curves.

### Credit, calibration and policy drift

| Estimator | Frozen raw advantage variance | Frozen variance with ≥60 decisions remaining | Frozen split-gradient cosine | Training raw advantage variance | Training split-gradient cosine | Critic RMSE |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A · GAE .95 | .084 | .072 | +.038 | .065 | −.083 | .649 |
| B · GAE .99 | .208 | .189 | −.031 | .184 | −.002 | .645 |
| C · Monte Carlo | .402 | .478 | −.040 | .418 | +.093 | .645 |

The identical frozen bouts show a 2.5× increase in variance for λ=.99 and a 4.8× increase for Monte Carlo over λ=.95. At 60 or more remaining decisions the factors are 2.6× and 6.6×. In the evolving rollouts, Monte Carlo's split-gradient cosine was more positive on average. That difference did not reproduce on the four shared frozen batches, and a larger same-policy sample would be needed to distinguish an estimator effect from adaptation and visitation. Even in the on-policy Monte Carlo arm the per-batch cosine ranged from −.611 to +.723. PPO normalized advantages before the actor update, so larger raw variance is not equivalent to a larger step size.

| Estimator | Endpoint KL from initializer, by seed | Training timeouts | Sampled direct timeouts | Simulator ticks/s |
| --- | --- | ---: | ---: | ---: |
| A · GAE .95 | .012 / .020 / .002 | 0.17% | 52/2,880 | 9,287 |
| B · GAE .99 | .066 / .083 / .006 | 0.13% | 56/2,880 | 9,405 |
| C · Monte Carlo | .029 / .036 / .116 | 0.10% | 60/2,880 | 9,404 |

The frozen sampled direct runner timed out in 20 of 960 bouts. All endpoint scripted bouts and greedy direct bouts finished. Similar training rates indicate that the estimator change had little computational cost. Rates include collection and PPO and exclude held-out evaluation. The maximum rollout joint log-probability discrepancy stayed below 0.000009 and valid-decision minibatches differed by at most one row.

## First multi-lineage self-play experiment

Use the independent feed-forward actor and **GAE λ=.95**. Keep the validated mechanics, complete action space, privileged critic, terminal objective and quarter-rate optimizer. Preserve the quarter-rate D initializer as lineage one. Create lineage two from genuinely independent random actor weights, with its own seed and optimizer. Warm it up in the same simulator against a bounded mixture of rule-based scripts. Use no V3, V4, B-73907 or quarter-rate actor weights or demonstrations from those learned policies. Require reproducible movement, valid attack conversion, and wins against Easy on new development seeds before placing it in full combat self-play. Preserve every warm-up checkpoint and keep the final promotion bank sealed.

Compare **same-lineage peers** with **cross-lineage peers** using both focal starts in both conditions. Give the same-lineage pair independent optimizer and rollout streams even when their weights initially match. Across conditions, each focal learner starts from its own fixed snapshot and retains the same historical opponents, scripts and rehearsal. Only the source of the existing 25% current peer share changes. Freeze each peer during rollout collection, swap roles, and match learner and peer data budgets. If the independent initializer cannot reach the entry gate within the warm-up budget, report that result before extending it. For retention during the peer comparison, use each lineage's own pre-league frozen actor as its teacher in both conditions. This avoids pulling the independently initialized lineage toward a V3 descendant.

Judge progress by sampled and greedy reciprocal scores against archived external opponents, the weaker lineage's performance, and reproducible changes in opponent-specific win profiles and behaviors. Include the approach specialist and disadvantaged armor. Report within-league scores and action diversity alongside those external measures. A pool whose members tie each other or accumulate more action entropy has not established stronger or more diverse combat. This is a proposed experiment. No independent warm-up or further training was started.

All 202 tests passed. Frozen controls and the interrupted attempt are in `out/league-credit-assignment-v1`. The completed comparison, checkpoints, midpoint evaluator, and paired report are in `out/league-credit-assignment-v2`. Run `python3 out/league-credit-assignment-v2/summarize.py out/league-credit-assignment-v2` to regenerate the tables. Existing source models and the final promotion holdout remain preserved.
