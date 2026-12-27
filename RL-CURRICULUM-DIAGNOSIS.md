# Curriculum v1 results and sampled-policy diagnosis

The run at `8464e01`, model seed 174, stopped at the Retaliation plateau. This analysis used existing checkpoints and evaluation-only interventions. No additional training was run.

## Run results

| Milestone | Server ticks | Greedy wins / 48 | Sampled wins / 48 |
|---|---:|---:|---:|
| Passive promoted | 189,767 | 48 | 47 |
| Limited promoted | 535,729 | 48 | 43 |
| Best Retaliation checkpoint | 724,301 | 36 | 1 |
| Last update | 912,125 | 22 | 0 |

Eight Retaliation checks yielded sampled wins of 0, 0, 0, 1, 0, 0, 0, 0. Greedy performance varied from 0/48 to 36/48. The sampled policy plateaued and the late greedy checkpoint regressed on its development matchup. The run stopped after seven checks without sufficient improvement in the weaker-mode score. It did not enter the Easy or Medium training stages.

| Original held-out opponent | Greedy wins | Sampled wins | Greedy dealt / received HP | Sampled dealt / received HP | Greedy / sampled attacks per tap as % |
|---|---:|---:|---:|---:|---:|
| Passive, 0–75 ms | 32/32 | 32/32 | 20.0 / 0.0 | 20.0 / 0.0 | 41.2 / 26.1 |
| Limited, 0–75 ms | 32/32 | 30/32 | 20.0 / 1.1 | 19.9 / 5.0 | 27.5 / 17.5 |
| Retaliation, 0–75 ms | 28/32 | 1/32 | 19.7 / 16.2 | 7.9 / 19.9 | 18.1 / 5.4 |
| Counterstep, 0–75 ms | 16/32 | 0/32 | 18.6 / 18.1 | 6.5 / 20.0 | 13.3 / 2.6 |
| Easy, 0–75 ms | 96/96 | 58/96 | 20.0 / 8.2 | 18.8 / 17.2 | 47.9 / 26.1 |
| Easy, 0–150 ms | 32/32 | 27/32 | 20.0 / 9.3 | 19.7 / 13.1 | 43.5 / 29.4 |

The only held-out timeouts were two sampled Limited bouts. The Easy result clears the numerical held-out threshold on its own. The full curriculum gate still fails because the run stopped at Retaliation and did not pass Easy development evaluation.

The run lasted 360 seconds. Collection plus PPO took 216.6 seconds at 4,212 server ticks/s. Simulator work took 81.3% of collection/update time, inference 6.5%, observation features 2.5%, control decoding and bookkeeping 3.1%, and PPO 5.9%. End-to-end throughput including evaluations was 2,532 ticks/s. Retaliation updates averaged 6.33 nats of entropy, approximately 0.0029 KL and 1.35% clipped surrogate. Gradients and clipping were active. The artifacts do not indicate a broken optimizer.

## Evaluation interventions

Freeze the selected policy and use 16 fresh mirrored pairs per opponent, starting at `98_620_000` and `98_621_000`. Evaluate the same inputs and state transitions under different action selection rules. The sampled draws use a seeded stream per evaluation. These are paired scenario contrasts, with sampling and later observations allowed to diverge.

| Selected checkpoint intervention | Retaliation wins / 32 | Counterstep wins / 32 |
|---|---:|---:|
| All greedy | 26 | 20 |
| All sampled | 0 | 0 |
| Greedy aim, sample other heads | 0 | 0 |
| Greedy movement, sample aim and tap | 11 | 0 |
| Sample only tap | 19 | 9 |
| Sample only aim | 15 | 7 |
| Sample only forward/back | 10 | 6 |
| Sample only strafe | 25 | 15 |
| Sample only jump | 3 | 5 |
| Sample only sprint | 25 | 24 |
| Sample only the four movement heads | 2 | 0 |
| Greedy with zeroed recurrent input | 28 | 26 |
| Sampled with zeroed recurrent input | 1 | 0 |
| All sampled at temperature 0.65 | 0 | 0 |
| All sampled at temperature 0.45 | 1 | 2 |

**Control coordination drives the collapse.** Across the two opponents, greedy forward was effectively constant, while sampled forward fell to ~78%. Jump rose from 2–3% to 36%. Jumps requested outside the recent-hurt window rose from 1–2% to 32% of decisions. Sprint rose from 7–10% to 47%. The sampled agent was within 3.4 blocks center-to-center on 14% and 9% of decisions against Retaliation and Counterstep, versus 24% and 20% for greedy. That radius is a spacing statistic. The picker still used the full hitbox, direction and reach. Retaliation attack sends per tap dropped from 18.1% to 6.1%, and Counterstep from 13.5% to 2.7%. On sampled tap states, substituting modal aim for analysis only would have picked at 6.7% and 3.0%. Most poor opportunities remained poor with the modal aim. This is consistent with sampling breaking pursuit and ground contact, followed by poorer timing and aim once in range. Independent jump sampling produced the largest isolated loss. Sprint sampling alone did not degrade these matchups.

The distribution assigns little probability to the coordinated policy used in greedy matches. On selected greedy Retaliation states, head entropies in yaw/pitch/forward/strafe/jump/sprint/tap order are 1.64/1.23/0.56/0.99/0.66/0.69/0.59 nats. The average joint probability of the complete modal tuple is about 1.5%. On sampled states the modal tuple still carries only about 1.7% and is executed about 1.9% of the time. The network ranks a useful coordination pattern slightly above alternatives in multiple heads, even while distributing most joint probability to other combinations. Changing one head changes future positions, so isolated effects cannot be added.

Hidden-state norms were similar for greedy and sampled Retaliation trajectories (4.13 and 4.22). Zeroing recurrent input for every step left the previous-action features intact. It improved the measured greedy results and did not rescue sampling. This is evidence against a simple hidden-state drift explanation. It does not establish how a separately trained feed-forward policy would behave. Selected greedy improved from 0/32 at Passive and 8/32 at Limited to 26/32 on fresh Retaliation pairs. The final update fell to 10/32 on those pairs. None of the Passive, Limited or final checkpoints won any sampled bouts in either fresh audit matchup.

## Next bounded comparison

Keep these duels and checkpoints as regression baselines. Test a small feed-forward policy with recent controls and observation deltas against the current GRU on matched budgets. Replace independent longitudinal, jump and sprint sampling with a learned joint movement command. Use a two- or three-tick commitment for ordinary travel, with separate fast tap and mouse updates and an observation-based early interrupt for hurt/landing. Mask physically impossible jump choices from local grounded state. Keep jumping for approach and critical timing possible. Use lower, explicitly per-head entropy for persistent movement and monitor near-range tap quality and groundedness. If using expert data, start with bounded approach/aim and selected timing demonstrations. Unfiltered cloning would copy the Fixed rule's high tap rate.

Compare pure sampling and greedy modes during the run. Use the existing dual-mode Retaliation and Easy gates. Counterstep stays outside training as a robustness probe. Predeclare budgets and stop conditions before running. Select on development seeds and use a new blind suite for confirming any candidate suggested by this audit. Simple temperature reduction is a baseline because the two tested temperatures still collapsed. No longer training is justified by these results alone.

## Fixed rule and client-side slowdown

Preserve all 12 tap/forward/jump ablation rows, 11 generalization cases, 5 cadence variants and the 80-bout reproduction in [the original audit tables](RL-CURRICULUM.md#fixed-rule). A new evaluation crossed the two tap cadences with local sprint attack prediction enabled or bypassed in both clients, using 32 fresh mirrored pairs per cell.

| Local sprint attack prediction | One-tick cadence | Five-tick cadence |
|---|---:|---:|
| Normal | 62/64 | 58/64 |
| Bypassed | 52/64 | 48/64 |

At one-tick cadence with prediction on, 4,456 requests were admitted and 816 dealt damage. The local prediction acts before server processing. A rejected request can still damp horizontal motion and clear local sprint when the client was sprinting. Turning off that prediction reduced the Fixed rule's win rate at both tested cadences by the same 10/64. The four-win cadence advantage persisted. This supports a separate client-side movement contribution, and leaves the observed higher-frequency advantage partly in timing/admission or trajectory changes. It does not isolate the `0.6` multiplier from local sprint clearing, and the larger cadence effect on earlier seeds varies with scenarios. Server admission, hurt resistance, damage and knockback remained enabled in all arms. The intervention did not validate sustained high CPS or more than one tap per tick.

Reproduction commands:

```sh
out/rl-venv/bin/python -B -m learning.curriculum_audit out/rl-curriculum-v1
out/rl-venv/bin/python -B -m learning.curriculum_audit out/rl-curriculum-v1 --locomotion
python3 -B -m learning.fixed_rule_audit --slowdown
```

The next engineering stages are outlined in the [combat analysis plan](COMBAT-ANALYSIS-PLAN.md). The deployed localhost pairing is documented in [Setup](SETUP.md#human-vs-fixed-rule).
