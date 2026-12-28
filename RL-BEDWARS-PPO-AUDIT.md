# PPO audit of the evolving league

Source run: `out/bedwars-evolving-league-20261228-132902` at `e403ddf`. It stopped normally at update 1,500 after 8,847,777 game ticks and 1,072.8 seconds. All 16 checkpoint hashes matched the progress log. This audit used 72,000 existing training summaries, 12,672 evaluation duels, the separate historical rating records, and six exact replayed training rollouts. A seventh rollout and small candidate-vs-reference evaluations were diagnostic only. All optimizer probes used in-memory copies. No model, production code, curriculum, or promotion files were changed.

## Development and direct results

Each row evaluates the same mirrored scenarios, with 864 duels per mode. The close column is the sampled win rate over the 288 full-diamond Max, Fixed and Counterstep anchors. Margin is mean HP dealt minus received.

| Checkpoint | Greedy W–L–T | Sampled W–L–T | Sampled close wins | Sampled crossed wins | Sampled HP margin |
| --- | ---: | ---: | ---: | ---: | ---: |
| Frozen V3 | 670–194–0 | 682–174–8 | 89.6% | 73.6% | +5.48 |
| Initial B-73907 | 660–204–0 | 690–166–8 | 88.2% | 75.7% | +5.43 |
| 300 | 598–262–4 | 616–230–18 | 72.2% | 70.8% | +4.07 |
| 600 | 462–382–20 | 456–378–30 | 37.5% | 60.4% | +0.99 |
| 900 | 608–240–16 | 586–250–28 | 77.8% | 62.8% | +3.29 |
| 1,200 | 624–168–72 | 586–248–30 | 77.8% | 62.8% | +2.04 |
| 1,500 | 592–238–34 | 568–284–12 | 73.6% | 61.8% | +1.69 |

The endpoint scored 68.5% greedy and 65.7% sampled versus B-73907 at 76.4% and 79.9%. Sampled performance fell from 41.5% to 8.5% when behind by at least four armor points, and from 78.1% to 61.5% on 7–10-block starts. Sampled Fixed close retention fell from 70/96 to 66/96 and Counterstep close retention from 94/96 to 66/96. AirReentry was an exception, rising from 44/96 to 50/96, with two more timeouts. The equal-weight sampled stopping score fell from 81.9% to 67.7%. All five measured updates missed the gain threshold.

The B-73907 columns below were evaluated during the audit on the same fresh 72 jobs per matchup used at the endpoint. The last row compares B-73907 with itself using the same learner and rival roles and their respective seeded sampling paths.

| Rival | B-73907 greedy | 1,500 greedy | B-73907 sampled | 1,500 sampled |
| --- | ---: | ---: | ---: | ---: |
| Frozen V3 | 36–36–0 | 32–34–6 | 40–32–0 | 36–36–0 |
| Frozen V4 | 26–36–10 | 26–28–18 | 30–42–0 | 34–36–2 |
| Frozen approach specialist | 30–42–0 | 32–40–0 | 38–34–0 | 26–46–0 |
| B-73907 | 40–32–0 | 38–30–4 | 36–36–0 | 30–42–0 |

The learner improved its sampled result against V4 relative to initialization and had mixed greedy results. It lost ground against the sampled approach specialist and B-73907. Against the distinct rater bank used during training, the 300, 600, 900 and 1,200 checkpoints scored 10–14–0, 10–12–2, 16–6–2, and 10–12–2 against B-73907. Each period drew 24 different mirrored assignments per rival. The 900 result therefore does not replace the matched endpoint comparison. The local `historical_ratings.csv` contains every historical rating result and weight. At each refresh the highest and lowest historical probabilities were close (for example 7.30% and 6.85% at 900), so the observed run did not concentrate that allocation on a single opponent.

## Probability, credit assignment and self-play

- Reconstructed updates 1, 301, 601, 901, 1,201 and 1,401 from their preceding checkpoint, scenario RNG state and saved rating weights. All 288 duel summary rows matched. Across 32,797 decisions, maximum absolute joint log-probability disagreement between collection and a fresh learner forward pass was 0.00000525. The starting PPO ratio stayed within 0.999995–1.000005. The same comparison at the endpoint, which was never optimized in the run, extended the maximum error to 0.00000715. Rollout and re-inference value estimates agreed within 0.000000433.
- Both use temperatures (yaw 1, pitch 1, forward .55, strafe .55, jump .7, sprint 1, attack 1, sneak 1, right-click 1) exactly once. The collector samples each categorical independently and adds selected log-probabilities. PPO recomputes that joint log-probability and sums per-head entropies. All nine heads were active. The ratio uses `exp(new_logp - old_logp)` with the correct signed clipped surrogate. Sampled controls are decoded from those same choices.
- Gamma is 1. With lambda .95, bootstrap value is zero at a true terminal and action chunks do not break GAE recursion. Independently computed lambda-return summaries agreed with the production advantages. Critic targets use unnormalized advantages plus rollout values. Only the actor advantages are normalized over valid decisions. Each replayed duel paid one terminal result. All 72,000 training and 12,672 evaluation returns agree with the +1 win/−1 other objective in the run summaries.
- The frozen opponent acts using its own delayed client view and features with an independent action stream, while learner-side decisions and rewards alone enter PPO. Evaluating the same endpoint from both player perspectives gave (+1, −1) and (−1, +1) for opposite winners and (−1, −1) for a timeout. Checkpoints use the same weights for the learner policy and its current-policy opponent throughout a rollout. The clipped policy gradient does not differentiate through the rival.

## Confirmed optimizer weaknesses

**The tail minibatch receives an equal optimizer step despite having far fewer valid decisions.** PPO shuffles chunks of up to 32 decisions, groups 32 chunks per minibatch, averages over valid decisions in each minibatch and applies Adam once per minibatch. The 1,200 checkpoint probe had 227 chunks. Over its three epochs the final three-chunk batches contained 71, 96 and 79 valid decisions. The other batches averaged about 916. As a contribution to each epoch's sum of minibatch mean losses, a tail decision received **9.5–13.0 times** as much weight as a typical full-batch decision. Adam and gradient clipping make parameter movements nonlinear, so that factor is for loss weighting, not the parameter update multiplier. The effect is random across shuffles and does not establish that the tail alone caused the regression.

**The value head predicts returns outside the possible range.** With terminal returns in [−1, 1], the critic output was outside that range for 4.3% of the initial audited decisions, 13.4% at 1,200 and 22.4% at the endpoint. At 1,200 its RMSE against realized returns was 1.00 and its explained variance was −0.008, despite 0.89 explained variance against its own bootstrapped lambda targets. For that rollout it was overoptimistic on self-play by +0.67 and historical matches by +0.80 in mean terminal-return units. All these Monte Carlo comparisons use individual outcomes as noisy targets and small on-policy samples. The support violation is exact. The size and consistency of critic miscalibration across the run is less certain.

The league used Adam at `3e-5`, betas (.9, .999), epsilon `1e-8`, no weight decay, a fresh optimizer on initialization, three PPO epochs, a .2 ratio clip, .5 value-loss weight, .004 entropy weight and a global .5 gradient norm cap. The 1,500 checkpoint stored 31,278 Adam steps, about 20.9 per rollout. The six exact replay rollouts had 4,725–6,505 decisions and six to eight minibatches per epoch. Across their six in-memory updates, 89–100% of minibatch gradients exceeded .5 before clipping. Mean minibatch norm by rollout was 0.96–1.26, with a maximum of 8.89. Mean fractions outside the PPO ratio clip during optimization were only 0.06–1.40%, with 0.05–0.82% actually clipped in the signed surrogate. Exact post-update joint KL on each rollout's own states was 0.00169–0.00402 nats. There is no evidence of an exploding probability ratio in those probes. The small KL moves accumulated across many updates.

Other implications are hypotheses. GAE's direct terminal signal is multiplied by `0.95^k`, about 0.0059 at 100 decisions and 0.000098 at 180. The value estimate therefore carries much of the long-horizon signal, even with undiscounted objective returns. Credit in stalled trajectories could be noisy or systematically weak when the critic is miscalibrated. Entropy rose from 3.15 to 5.00 nats in the probe minibatches. Those batches visited different states, and this alone does not isolate the entropy coefficient as the cause. The critic and policy share an encoder. In the full 1,200 probe batch the encoder gradient norms were 0.330 actor, 0.039 value, and 0.020 entropy before clipping. This single comparison does not support declaring critic gradients dominant.

## Checkpoint drift and timeouts

KL uses the forward divergence from B-73907 to each checkpoint, in nats on one fixed bank of 15,650 feature vectors drawn from initial, 600 and 1,500 diagnostic rollouts. Summing the per-head KL gives the exact joint KL for conditionally independent actions. These groups describe correlated observations and do not establish which feature caused the drift. Far and near groups use the stored client-view distance feature.

| Update | 0 | 100 | 200 | 300 | 400 | 500 | 600 | 700 | 800 | 900 | 1,000 | 1,100 | 1,200 | 1,300 | 1,400 | 1,500 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Joint KL | 0 | .10 | .48 | 1.96 | 3.36 | 3.65 | 5.81 | 5.01 | 3.00 | 2.84 | 2.51 | 2.53 | 3.02 | 2.61 | 2.37 | 3.02 |

At the 600 trough, pitch alone contributed 3.82 nats and changed its greedy choice on 84.7% of the bank, yaw contributed 0.81, attack 0.49, and forward 0.32. At 1,500, pitch was 1.19, yaw 0.58, strafe 0.52, forward 0.30, attack 0.18 and jump 0.16. Sneak and right-click were 0.016 and 0.041. At 1,500 drift was larger beyond six blocks (4.21 vs 2.14 at or within three), airborne (3.68 vs 2.53 grounded), and behind by at least four armor points (4.19 vs 2.44 within three points). These are observation slices, often overlapping. Sampled right-click still changed in behavior, with blocked ticks rising from 3.8% to 9.0%, so a small head KL is not evidence that blocking was unchanged.

Training logged 2,445 timeouts; 1,491 (61.0%) came from current self-play despite its 25% bout share. Self-play timeouts by 300-update interval were 17, 96, 540, 582 and 256 out of 3,600 each. In the fixed development panel greedy timeouts went from 0 to 72 at the peak and 34 at the endpoint. The 72 peak cases averaged 96.4% backward input, 47.3% jump, 1.07 HP dealt and 9.55 received. All 34 greedy endpoint timeouts were in the four-or-more armor-point disadvantage group. The 12 sampled endpoint timeouts instead averaged 12.77 HP dealt and 12.88 received. Sampled overall attack requests per tap declined from .355 to .241, and accepted hit rate from 1.17 to .99 per second.

Undiscounted −1 makes a timeout equal in return to losing now. It does not reward delaying a guaranteed loss. A retreat that rarely yields a win can be preferable to an immediate certain loss, and repeated weak attacks can also time out without retreating. Longer episodes provide more decision samples and are more dependent on bootstrapping. The traces confirm these behavioral changes and the absence of a reward-sign bug. They do not identify a single causal link from GAE, entropy or the minibatch defect to the regressions.

## Bounded next comparison

Hold B-73907 initialization, terminal rewards, equipment, action temperatures, the league mixture including 25% current self-play, and seeded scenario assignments fixed. Use two fresh matched seeds and 75 updates per arm, with a ten-minute total wall budget and checkpoints at 25, 50 and 75. Use the pinned starting historical distribution for this short pre-refresh window. Current-policy rivals still track the respective arm and stay frozen for their collection period.

| Arm | PPO settings |
| --- | --- |
| Existing control | Current three epochs, `3e-5`, clip .2, padded-chunk minibatches and no distillation |
| Conservative PPO | Shuffle valid feed-forward decisions into balanced batches of about 512, two epochs, `1e-5`, clip .10 and joint KL guard at .0025 measured on the collected states |
| Conservative + retention | Same conservative settings plus the existing .03 confidence-gated V3 term on legacy heads in won close rehearsal |

This three-arm design tests the conservative package and the incremental retention term. It does not isolate the effects of the individual conservative settings. Keep the critic architecture and GAE fixed initially, and instrument Monte Carlo calibration, support violations, gradient norms by loss, clip fractions, tail batch sizes, and exact per-update and anchor KL. If the package helps but calibration stays poor, the next small ablation can compare a bounded critic or a longer trace without changing policy observations. Neither is part of this comparison.

Use matched greedy and sampled development anchors, at least 96 bouts per key anchor cell, and direct comparisons against B-73907 and the approach specialist. Read outcomes alongside timeouts, pitch/forward drift, damage margin and kit-disadvantage strata. Continue only if gains or losses reproduce across both seeds. The promotion holdout remains sealed.

## Local diagnostic artifacts

The reproducible probe and per-phase breakdowns are in `out/bedwars-evolving-league-ppo-audit`. From the rollout worktree, run `PYTHONPATH=. ../SwordBot/out/rl-venv/bin/python -B out/bedwars-evolving-league-ppo-audit/swordbot_ppo_probe.py` to regenerate the read-only diagnostics. The probe applies a total of seven optimizer updates to transient model copies and produces no trained checkpoint.
