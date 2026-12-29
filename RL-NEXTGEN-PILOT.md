# Bounded flat-ground schema pilot

Four arms evaluated the same body-yaw duel scheduler and optional S0B feedback transport. A was frozen B-73907. B continued the original v1 policy. C attached the v2 encoder and zero-initialized residual to the frozen B-73907 prior, starting each expanded rotation head with 1.5% total probability on its new bins. D had independently initialized v2 weights. Its initial rotation logits favored smaller mouse movements but no motor action was fixed. V2 stored ten decisions of causal observation/action history, nominally 0.5 seconds. V1 kept its original observation width and action history. The v2 schema retains the configurable three-press and rolling 30-CPS interface. All training arms used one press per tick.

Training used terminal-only +1 win and −1 loss or timeout, undiscounted returns, GAE λ=.95, and the existing balanced clipped PPO update. All learners shared the same pretrained privileged critic initialization. The hidden critic inputs were isolated from actor inference. The critic uses the original observation lane for all arms. The fresh actor cannot access that original lane. B and C used actor rate 7.5e−6. D used 1e−4 from scratch. Critic rate was 3e−5. No selective distillation or auxiliary damage reward was used in this experiment. Each B/C seed used the same deterministic scenario stream until that arm reached each interaction cutoff. Brief tail bouts were truncated at the remaining budget to make the server-tick counts exact.

Each of the six training runs used 220,000 server ticks, at seeds 122119 and 122309. The command capped total wall time at 1,750 seconds including evaluation, with eight local workers and an explicit final-evaluation reserve. All milestones were archived. The existing compiled prototypes were not selected as the reference backend.

## Opponents and evaluation

The B/C population uses 40% broad scripted opponents, 25% learned references, 15% HumanReentry, P4 or FourRule, and 20% close rehearsal against Max or Fixed. Drawn kit and latency bands vary independently of the style. The scouting population includes Easy, Medium, Hard, Reset, Critical, BlockTrade, Spacing and four hash-verified learned checkpoints including B-73907. P4 and FourRule retain their own actions and are separate identities. D follows a progressive mixture. It starts mostly with Passive and Limited, then gradually includes Retaliation, Easy, Medium and more of the broad pool. Stationary foundations start close with a small yaw error and a 2.4–4 HP opponent. Earlier foundation cells remain available in later stages.

The progress panel has 24 mirrored fights per checkpoint and samples Easy, Fixed, HumanReentry, AirReentry, HeldoutRetreat and B-73907. A separate final pilot bank contains 96 mirrored fights per checkpoint and inference mode. It includes novel-for-this-pilot combinations such as AirReentry, PatientBlock and WideCounter, learned references, the specialist opponents, and crossed starting distance, kit and RTT. Candidate cross-play uses 32 mirrored bouts per pair, seed and inference mode on a third scenario stream. This report uses these diagnostic banks only. The sealed promotion holdout was not read.

Motion summaries report range from server poses as an evaluation metric. Actor decisions use only the delayed applied client view. “Re-entry” means returning within 3.4 blocks after crossing four blocks following first contact. “Flee closure” means separation shrank on a sampled server tick while the other player moved outward. These are descriptive conditions, not inferred tactical intent. A recent-velocity takeoff or sprint-start packet after firing C02 is a timing indicator. Neither proves a deliberate reset or its causal effect. Reported damage sums accepted modeled hit damage and can include lethal overkill.

## Results

All six learners reached exactly 220,000 ticks, **1.32 million training ticks** in total. Training and the initial evaluation completed in **3:54**, and the checkpoint-only crossed and reciprocal follow-up took **55 seconds**. The original 24 checkpoints and both evaluation banks are preserved under `out/nextgen-v2-pilot-1/`. Actor log-probability error between rollout and PPO recomputation stayed below **7.2e−6**.

### Learning curves

Sampled raw win rate on the 24-fight monitor per training seed, pooled over both seeds for B, C and D. A is the fixed reference. Timeouts are counted as failures here.

| Training ticks per seed | Frozen A | V1 continued B | V2 migrated C | V2 fresh D |
|---:|---:|---:|---:|---:|
| 0 | 66.7% | 66.7% | 66.7% | 0% |
| 44,000 | 66.7% | 70.8% | 58.3% | 0% |
| 110,000 | 66.7% | 62.5% | 75.0% | 0% |
| 220,000 | 66.7% | 75.0% | 70.8% | 0% |

| Arm | Mean active train seconds per seed | Active ticks/s | Monitor win points per million ticks | Monitor win points per active minute | Monitor win points per elapsed pilot minute |
|---|---:|---:|---:|---:|---:|
| B | 23.69 | 9,287 | +37.9 | +21.1 | +2.14 |
| C | 36.70 | 5,994 | +18.9 | +6.8 | +1.07 |
| D | 29.42 | 7,477 | 0 | 0 | 0 |

Active time includes rollouts and PPO updates. The elapsed-minute denominator includes all training and the initial evaluation across all arms, before the checkpoint-only follow-up. These are descriptive endpoint slopes across a short, nonmonotonic monitoring series. Improvements on the monitor did not carry over to the independent crossed bank.

The first terminal evaluation coupled the distance and kit cells through its index pattern. It is retained as an independent probe but does not support isolated distance conclusions. The checkpoint-only follow-up crossed all 3 distance bands × 4 kit assignments × 4 RTT settings, with two independent seeds per cell and both seats per seed. Opponent labels were balanced and independently shuffled. It had **192 bouts per policy/seed/mode**. The separate direct follow-up swapped actual actor roles, including spawn, kit, link and sampling stream. Frozen A versus itself scored exactly 50% in both modes. Use these follow-up panels for competitive and condition conclusions.

### Competitive results

| Arm | Crossed sampled win / timeout | Crossed greedy win / timeout | Sampled score vs A in reciprocal duels | Greedy score vs A |
|---|---:|---:|---:|---:|
| A | 55.2% / 5.2% | 65.6% / 4.2% | 50.0% | 50.0% |
| B | 53.1% / 5.7% | 65.1% / 2.6% | 54.3% | 50.0% |
| C | 46.4% / 6.8% | 66.7% / 2.6% | 47.7% | 50.0% |
| D | 0 / 49.5% | 1.0% / 84.4% | 27.7% | 29.3% |

Direct scores count a timeout as half a point. Timeouts were training losses. B scored **53.1% sampled and 50.0% greedy** against C in 128 reciprocal bouts per mode. Sampled B vs A scored 54.7% and 53.9% across training seeds. C vs A scored 50.0% and 45.3%. D won no bouts against A. The uncertainty on 128 bouts and two learner seeds does not establish a promotion. On the crossed bank C lost **8.1 sampled score points vs A**, with a paired geometry-bootstrap interval of **−14.6 to −2.3 points**, and **6.3 points vs B**, interval **−10.9 to −2.1**. Greedy C−A was +0.3 points with interval −3.4 to +3.9. The intervals resample geometry pairs, so they do not estimate training-seed uncertainty.

Crossed **sampled raw wins** by condition:

| Arm | Close / 7–10 blocks / long | Equal armor / severe deficit | Both RTT <40 ms / learner slower ≥40 ms / rival slower ≥40 ms |
|---|---:|---:|---:|
| A | 53.1 / 59.4 / 53.1% | 48.1 / 4.2% | 54.2 / 37.5 / 70.0% |
| B | 46.9 / 59.4 / 53.1% | 48.1 / 8.3% | 58.3 / 41.7 / 58.8% |
| C | 39.1 / 54.7 / 45.3% | 35.2 / 0% | 43.8 / 39.6 / 52.5% |
| D | 0 / 0 / 0% | 0 / 0% | 0 / 0 / 0% |

Severe deficit means at least seven fewer armor points, with HP and weapon still varying. C won **0/96** severe-deficit bouts and **50/128** close starts in sampled evaluation. A won **2/48** and **34/64** in those same cells. C was nearly unchanged in greedy play and had 59.4% greedy close wins vs A's 62.5%. The sampled weakness also appeared against individual specialists. Against Fixed, HumanReentry, P4 and HeldoutRetreat the pooled sampled C win rates were 50.0%, 25.0%, 37.5% and 75.0%, versus frozen A at 62.5%, 37.5%, 50.0% and 87.5%. Both learned V2 modes retain independent action heads. The study did not isolate widening, the added observation features, or the prior-residual optimization as separate causes.

### Behavior and fresh curriculum

Crossed sampled behavior. Pursuit and closure use only windows where the opponent is moving away. A sprint restart is a generated start-sprint within 200 ms of the learner generating an attack. Jump near velocity means takeoff within 150 ms of one applied impulse.

| Metric | A | B | C | D |
|---|---:|---:|---:|---:|
| Median first range contact, server ticks | 15.5 | 15.5 | 15.5 | 22 |
| Mean spacing, blocks | 4.93 | 4.97 | 4.97 | 6.07 |
| Inward pursuit / gap closing while rival flees | 60.7 / 10.2% | 58.3 / 8.9% | 51.8 / 7.3% | 1.8 / 0.1% |
| Returned after range exit / mean return ticks | 97.9% / 19.8 | 97.7% / 20.2 | 97.1% / 20.4 | 88.9% / 38.9 |
| Valid picks / taps beyond 3.6 blocks | 30.5 / 59.2% | 29.6 / 60.0% | 25.3 / 62.4% | 0.1 / 93.6% |
| Takeoffs per decision / takeoffs near velocity | 2.3 / 95.5% | 2.3 / 96.1% | 2.5 / 83.1% | 5.9 / 3.2% |
| Sprint restart per attack send / accepted critical share | 22.5 / 24.4% | 22.1 / 24.1% | 23.0 / 25.7% | 25.0 / 38.5% |
| Blocking at decision / yaw step above 27° | 3.6 / 0% | 3.7 / 0% | 4.0 / 0.7% | 43.1 / 2.5% |
| Mean damage dealt / received | 13.60 / 11.13 | 13.46 / 11.66 | 12.59 / 12.36 | 0.14 / 13.58 |

All sampled policies eventually met the range threshold because opponents can close the gap themselves. D's inward-pursuit and valid-pick numbers show why contact alone is a poor proxy for learned approach. Its apparent critical and sprint-restart percentages have small attack denominators and do not establish useful learned techniques. Greedy D had only 1.0% crossed wins, 84.4% timeouts and a 0.2% tap pick rate. Its blocking frequency and timeouts did not translate into positive terminal returns.

In the separate Passive/Limited foundation bank, fresh D improved from **0/48 to 4/48 sampled wins** and **0/48 to 6/48 greedy wins**. It produced just **13 wins across 2,286 training bouts**, despite the progressive allocation and weak initial defenders. The data support small foundation learning with very sparse positive trajectories, without reliable attack acquisition or transfer. A later stage scheduled by elapsed ticks exposed it to more difficult opponents before it had mastered the previous stage. No return or likelihood bug appeared in the measured parity checks.

## Recommendation

Keep frozen B-73907 as the competitive reference and preserve continued V1 and migrated V2 as candidates. Do not scale these configurations or unlock multi-tap training from this evidence. Use the crossed panel to isolate frozen one-tap V2 migration from subsequent PPO, including a no-new-bin control. For a fresh learner, start with an independently seeded one-hit stationary acquisition stage with achievable positive returns, require a held-out sampled skill gate, and only then add positional variation and retaliation. Keep a measured rehearsal share when the next stage opens. Use direct cross-play and sampled retention to judge improvements alongside the wall-clock cost.

## Reproduction

```sh
../SwordBot/out/rl-venv/bin/python -B -m learning.nextgen_pilot \
  --output out/nextgen-v2-pilot-1 --ticks 220000 --seconds 1750 --workers 8
../SwordBot/out/rl-venv/bin/python -B -m learning.nextgen_crossed out/nextgen-v2-pilot-1 --workers 8 --seconds 240
python3 -B -m learning.nextgen_report out/nextgen-v2-pilot-1 > out/nextgen-v2-pilot-1/summary.json
PATH="../SwordBot/out/rl-venv/bin:$PATH" bash test.sh
```

Use a new output directory for a rerun. The original checkpoint files and all observed intermediate weights stay local. The rollout artifact stores scenario IDs, arm/seed, separate sampled and greedy scores, and per-fight behavior. See the [separate melee jump-reset plan](MELEE-JUMP-RESET-PLAN.md) for the next controlled localhost mechanics test.
