# Quarter-rate league evaluation and action coordination

**Retain both quarter-rate D checkpoints for architecture experiments and frozen B-73907 as the reference.** The new direct panel gives limited support to a competitive gain, and neither coupling samples within a tick nor making movement sampling more persistent improved the frozen candidates. Test learned conditional sampling and additional memory as independent factors before choosing either architecture.

## Evaluation design

The direct bank crossed three distance bands, four armor assignments and four directional latency layouts, with four fresh scenario seeds per cell and two physical seats per seed. This produced 384 bouts per policy, rival and inference configuration. The three learner policies were frozen B-73907 and unchanged quarter-rate checkpoints at update 250 from training seeds 55261 and 59473. The rivals were frozen B-73907, V3 and the approach specialist. The checks hash-verified the archived references and logged every tested learner digest. The final promotion bank was never loaded.

The main comparison includes nominal sampling, all-head temperature multiplier .55, greedy against greedy, and greedy against the same nominally sampled rival. An additional nominal and greedy bank reuses the same assignments while swapping which checkpoint faces the learner role and its health, equipment, clock and RNG stream. The reciprocal scores average both role orientations. The mixed inference comparisons keep the rival mode fixed. B-73907's 44.8% score against itself in the original greedy role illustrates why the reference-relative and reciprocal comparisons matter. A physical-seat mirror alone keeps the learner role's scenario conditions attached to the learner.

The separate coordination bank uses 96 fresh mirrored bouts per policy, rival and intervention against sampled frozen B-73907 and the approach specialist. All of these runs evaluated existing weights. No optimizer or scenario-curriculum change was involved.

## Direct results

The larger evaluation finished 13,824 forward-role duels and 6,144 additional reciprocal duels. Scores below count a timeout as half a win for cross-play reporting only. PPO's terminal objective is unchanged. The frozen row includes B-73907's self-cell scored symmetrically around 50%. Each candidate–rival cell pools 1,536 bouts across the two checkpoints and two role orientations. The frozen-reference comparisons against V3 and the specialist use 768 bouts per cell.

| Rival | Frozen B-73907 sampled | Quarter-rate D sampled W–L–T | Frozen B-73907 greedy | Quarter-rate D greedy W–L–T |
| --- | ---: | ---: | ---: | ---: |
| B-73907 | 50.0% | 49.5% (760–776–0) | 50.0% | 50.3% (772–764–0) |
| V3 | 52.9% | 52.7% (808–726–2) | 51.6% | 52.7% (810–726–0) |
| Approach specialist | 47.9% | 49.5% (760–776–0) | 47.1% | 46.7% (718–818–0) |

Across rivals, quarter-rate D gained **0.28 percentage points** nominally sampled, with a paired 95% interval of **−0.98 to +1.61**, and **0.35 points** greedy, with an interval of **−0.65 to +1.39**. The sampled approach matchup gained 1.56 points (−1.30 to +4.30). In the one-orientation intermediate panel, pooled performance was −0.35 points relative to the corresponding frozen control (−2.78 to +2.08). The earlier small-panel gain did not reproduce as a clear improvement.

Against the same sampled rivals, changing quarter-rate D to greedy shifted the two checkpoints by −2.43 and +0.09 points in the original orientation. The larger direct panel therefore did not reproduce a general competitive advantage for greedy inference. The preceding decline on sampled scripted retention remains a distinct result. In the original orientation, sampled quarter-rate changed close starts by −2.47 points and approach starts by +1.30 relative to frozen B-73907, with intervals spanning zero. These paired intervals resample scenario seeds and retain both seats, rival assignments and the two evaluated checkpoint provenances.

## Coordination findings

With nominal sampling, quarter-rate D played its full nine-head modal tuple on **25.0%** of decision ticks. The product of modal head probabilities predicted **24.7%** on those same visited states. The corresponding observed and predicted values on the five locomotion heads were **71.9% and 72.0%**. This is consistent with the actual independent sampling path. It does not show an input-decoding defect or say that actions are independent after averaging over different observations.

| Quarter-rate D, same sampled rivals | Nominal sampled | Intermediate | Greedy |
| --- | ---: | ---: | ---: |
| Model head entropy, summed nats | 3.20 | 1.83 | 3.29 |
| Decisions within 3.4 blocks in client view | 28.7% | 34.8% | 38.2% |
| Any locomotion head changed from last decision | 47.7% | 29.8% | 11.7% |
| Sprint request changed | 35.7% | 22.6% | 4.0% |
| Attack tap changed | 22.4% | 13.3% | 4.6% |
| Jump request changed | 7.5% | 6.7% | 7.2% |
| Sneak request changed | 3.8% | 0.1% | 0.0% |
| Right-button selection changed | 7.0% | 0.2% | 0.0% |
| Actual client blocking | 3.5% | 0.1% | 0.0% |
| Attack packets per tap | 27.1% | 35.1% | 38.1% |
| Accepted hits per tap | 6.4% | 7.1% | 7.5% |

Greedy head entropy describes the model distribution on its visited states. Its executed actions are deterministic. Most nominal entropy was in pitch (1.01 nats), yaw (.86), sprint (.49), and attack (.34). Forward and strafe were already concentrated, at .09 and .11 nats. The most frequent motion and combat tuple was forward, left, no jump, sprint request, no sneak, attack tap, right button released. It occurred on 57.2% of nominal sampled decisions, 74.8% at intermediate temperature, and 87.6% greedy. A sampled sprint A–B–A reversal occurred in 19.2% of three-decision windows, versus 2.3% greedy. A jump request is not a takeoff. Nominal jump requests occupied 4.0% of decisions, with 2.7% of decisions both grounded and requesting jump. A simultaneous tap and held-right request occupied 2.1% of decisions. Those counters describe inputs and visible client state. They do not establish deliberate sprint resets, jump resets, or block-hitting.

| Frozen candidate intervention | Wins / 384 | Change vs nominal, percentage points | Paired scenario interval |
| --- | ---: | ---: | ---: |
| Nominal sampled | 156 | 0 | — |
| Intermediate | 158 | +0.5 | −5.7 to +6.3 |
| Greedy versus sampled | 150 | −1.6 | −6.8 to +4.2 |
| Modal-aligned shared quantile on half the ticks | 156 | 0.0 | −5.2 to +5.2 |
| Reuse independent locomotion quantiles for three ticks | 146 | −2.6 | −7.8 to +3.1 |
| Zero the older seven action features | 162 | +1.6 | −3.7 to +6.8 |

The shared-quantile intervention covers the seven non-aim heads. It maintains each head's categorical marginal at a fixed visible observation and preserves tuple support through a 50% independent branch. It raised the dominant movement and combat tuple from 57.2% to 62.6% and improved attack packets per tap from 27.1% to 29.2%, with identical win counts. Reusing locomotion quantiles allows every action to change with the observation while lowering random variation across decisions. It reduced locomotion changes to 28.6% and sprint A–B–A reversals to 7.3%, with a lower point estimate for win rate. Once the policy and simulator react to their own previous actions, the persistent draws need not have the same conditional marginals. These measures do not justify making global action persistence part of the trained policy.

The actor sees a relative-position delta and two recent frames of legacy actions. Sneak and right-click history include only the newer selection, alongside the current visible state. Zeroing the older legacy frame raised total entropy from 3.20 to 3.44 nats and locomotion changes from 47.7% to 52.4%. The checkpoint therefore uses those inputs, and removing them changes control behavior without a clear win-rate effect. The intervention does not test whether longer, learned memory would infer opponent motion or packet timing more effectively. The [earlier GRU study](RL-ACTION-STUDY.md) favored the feed-forward model in its short curriculum and confounded joint movement with forced duration. It gives no direct comparison of the proposed architectures.

## Proposed controlled architecture comparison

Use configuration D at quarter rate as the control and cross two changes in a 2×2 design.

| Arm | Decision history | Action distribution |
| --- | --- | --- |
| A | Existing feed-forward actor and visible history | Independent heads |
| B | Same feed-forward actor | Within-tick conditional heads |
| C | Residual 32-unit GRU over the same visible decision stream | Independent heads |
| D | Same residual GRU | Within-tick conditional heads |

Start each fresh seed from the same archived quarter-rate checkpoint. Split the existing two checkpoint provenances across matched seeds and report by provenance. Initialize new residual output projections to zero so early logits, temperatures and action distributions reproduce the corresponding starting checkpoint. For conditional heads, keep aim and planar movement available every tick and feed the earlier selected tokens into residual logits for subsequent controls. Predeclare the order yaw, pitch, forward/back, strafe, sprint, jump, sneak, right-click, attack. This allows context-dependent combinations without imposing a legal-action mask, scripted cadence or committed movement duration. Every existing value of every head stays reachable.

Use the existing pretrained privileged critic, critic optimization, terminal reward, PPO settings, historical sampling, 25% current-policy self-play and selective B-73907 retention. Keep the critic independent of the actor recurrence and inputs. During collection, save the joint log probability as the sum of chosen conditional log probabilities. During PPO, recompute it using the stored action prefix and actor observation history. Compare exact or seeded estimates of head entropy and teacher KL with a small enumerable fixture. For retention samples, average the conditional KL over prefixes drawn from the frozen B-73907 teacher and keep the existing confidence/range gates. Test zero-residual distribution parity, sampled-prefix reproducibility, opponent snapshot parity, and no-authoritative-feature exposure before any training.

The current corrected optimizer shuffles individual feed-forward decisions and deliberately rejects recurrent actors. The older GRU path uses padded chunks and the unbalanced minibatch scheme. A fair recurrent arm must replay ordered sequences from each duel, reset independently, and preserve terminal masks and per-decision denominators. Keep balanced counts of valid decisions per optimizer step. Recompute hidden state under the current weights before each tranche, using the recorded client observations from that same duel for burn-in. Score and differentiate only the designated valid decisions. Verify whole-duel versus chunked inference, per-seat recurrent resets, identical seeded replay across worker counts, and finite ratios close to one before PPO updates.

A proposed first budget is **100 updates × 48 bouts per arm for each of two matched seeds**, with checkpoints and development evaluation at updates 0, 50 and 100. Measure recurrent throughput in a correctness smoke before setting a common time cap. At the endpoint, use new mirrored and reciprocal direct development seeds, the same sampled rival in controlled inference contrasts, and fixed scripted retention and crossed armor/distance/latency panels. Compare nominal sampled strength first. Treat greedy, cooled inference, calibration, entropy, reach conversion and control persistence as secondary measures. Require a consistent gain across training seeds over quarter-rate D in direct strength and close retention before a larger run. Keep the final promotion holdout sealed. No architecture training was launched in this evaluation.

## Reproduce

From the rollout worktree, use a fresh output directory.

```sh
run=out/league-coordination-reproduction
../SwordBot/out/rl-venv/bin/python -B -m learning.league_coordination --output "$run"
../SwordBot/out/rl-venv/bin/python -B -m learning.league_coordination --output "$run" --reverse
../SwordBot/out/rl-venv/bin/python -B -m learning.league_coordination_probe --output "$run/probe.jsonl"
```

All 193 tests passed, including categorical marginal preservation and exact sampled-outcome parity between the observational probe and the ordinary collector. Raw evaluation summaries, exhaustive joint-command counters and the paired analysis are in `out/league-coordination-v1`. Existing checkpoints and promotion fixtures were preserved.
