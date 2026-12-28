# Bedwars overnight multiprocessing results

The eight-worker `current` profile completed 73,807,072 simulated server ticks, 16,664 updates and 761,178 training duels in 2 h 47 m 27 s. It stopped on the configured sixth stagnant development check. **The selected model improved approach combat and failed promotion on sampled retention.** The last checkpoint is substantially worse in close full-diamond fights.

The source run is `out/bedwars-overnight-mp-v1` in the `SwordBot-rollout-mp` worktree. All original files remain in place. The separate `out/bedwars-overnight-mp-review-v1` directory contains `updates.csv` with all 16,664 update rows, `evaluation.csv` with every evaluation cell, `development.csv`, compressed decision and attack traces, probe results and a SHA-256 inventory. The review uses saved logs and bounded evaluation-only replays. No PPO updates or simulator changes were made.

## Learning curves and selection

`selected.pt` matches the policy tensors in `checkpoint-008254.pt`, recorded at **36,061,824 ticks**. Selection used the development score before the independent holdout. `latest.pt` is the 73,807,072-tick checkpoint. Development cells reuse the same small seed bank. Each approach or retention column below contains 32 duels per inference mode. Training wins are weighted by matches within the interval leading to each checkpoint.

| Checkpoint update | Ticks (M) | Dev score | Approach greedy | Approach sampled | Retention greedy | Retention sampled | Interval training wins | Stale |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Frozen V3 | 0 | 0.808 | 20/32 | 24/32 | 26/32 | 28/32 | — | — |
| 1,609 | 7.08 | 0.763 | 22/32 | 18/32 | 28/32 | 28/32 | 70.5% | 1 |
| 3,220 | 14.10 | 0.791 | 24/32 | 22/32 | 28/32 | 22/32 | 72.6% | 2 |
| 4,904 | 21.44 | 0.823 | 22/32 | 22/32 | 28/32 | 30/32 | 72.3% | 3 |
| 6,577 | 28.74 | 0.822 | 24/32 | 24/32 | 24/32 | 22/32 | 73.1% | 4 |
| **8,254** | **36.06** | **0.870** | **22/32** | **26/32** | **32/32** | **24/32** | **71.9%** | **0** |
| 9,927 | 43.37 | 0.826 | 26/32 | 22/32 | 24/32 | 24/32 | 73.9% | 1 |
| 11,439 | 50.08 | 0.443 | 28/32 | 22/32 | 0/32 | 0/32 | 65.1% | 2 |
| 12,789 | 56.19 | 0.434 | 24/32 | 24/32 | 0/32 | 0/32 | 53.6% | 3 |
| 14,099 | 62.13 | 0.392 | 22/32 | 24/32 | 0/32 | 0/32 | 54.8% | 4 |
| 15,392 | 68.02 | 0.383 | 22/32 | 24/32 | 0/32 | 0/32 | 55.6% | 5 |
| 16,664 | 73.81 | 0.521 | 30/32 | 28/32 | 0/32 | 0/32 | 56.8% | 6 |

The best combined performance arrived at 36.06M. The major break happened between 43.37M and 50.08M. In the 44–45M and 48–49M bins, mean update win rate dropped from 74.6% to 54.6%, jump requests rose from 7.8% to 54.3%, and right-button actions other than release rose from 11.7% to 25.8%. Across all 72.93M learner decisions, sneak was chosen on 14.5% and right-button actions other than release on 24.8%. The late improvement in approach never restored retention. Mean summed action entropy rose from 3.79 in the first interval to 6.77 in the last. Mean approximate KL per update fell from about 0.0006 around selection to 0.0002 in the last interval. The logs show gradual policy drift and a behavioral regime change. They do not identify an unstable single PPO update.

## Independent holdout

Each cell has 128 duels and 64 mirrored seed pairs. HP margin is mean damage dealt minus received. Every cell had zero timeouts. The ran-once holdout scored the development-selected checkpoint and frozen V3.

| Matchup | V3 greedy wins | Selected greedy wins | Greedy HP margin V3 → selected | V3 sampled wins | Selected sampled wins | Sampled HP margin V3 → selected |
|---|---:|---:|---:|---:|---:|---:|
| Max | 128 | 128 | +5.23 → +6.91 | 126 | 116 | +5.05 → +4.84 |
| Fixed | 76 | 96 | +0.81 → +1.62 | 100 | 76 | +2.82 → +0.44 |
| Counterstep | 126 | 128 | +6.18 → +7.00 | 126 | 106 | +6.65 → +2.65 |
| Medium approach | 108 | 114 | +8.65 → +7.49 | 120 | 110 | +9.82 → +6.45 |
| OpeningCrit approach | 52 | 74 | −1.40 → +1.74 | 38 | 54 | −3.07 → −0.56 |
| HeldoutRetreat approach | 108 | 128 | +5.51 → +9.03 | 92 | 122 | +3.86 → +6.91 |

Greedy passed every gate. The aggregate approach score gained +0.162 greedy (95% paired seed-bootstrap interval +0.097 to +0.228) and +0.108 sampled (+0.031 to +0.187). Sampled Medium's win-change lower bound was −17.2 points, outside the allowed −12.5. Sampled Max, Fixed and Counterstep failed retention. The win differences were −7.8, −18.8 and −15.6 percentage points respectively. Fixed and Counterstep also failed the HP-margin lower-bound check. The strongest transferable improvements here are opening trades and fighting HeldoutRetreat. They coexist with meaningful regressions in sampled close trading and the Medium approach.

## Behavioral replays

The representative sample used eight prelisted seed indices, both seats, and all six opponents. Each policy/mode cell has 96 duels, half 7–10-block approaches and half full-diamond rehearsal. All 384 replayed V3 and selected outcomes matched the archived ticks, health/damage totals, taps, attack requests and accepted-hit counts. The last policy and interventions are diagnostic comparisons. They did not enter checkpoint selection.

### Blocking and sneak

- The selected policy had local block active on 1.6% of greedy and 12.5% of sampled inputs. It blocked 20/538 greedy and 86/662 sampled incoming accepted hits, preventing about 21 and 78 HP in those replays by the simulator's same-hit damage formula. The expanded initialization sampled block on 7.6% of inputs, so early block events already occurred from exploration.
- The selected sampled policy emitted C02 and C08 in the same client tick 318 times across 1,256 use starts. The expanded initialization did so 304 times in 964 starts. The joint pattern is real, but these counts do not establish improved synchronization. In Counterstep seed `182300001`, seat 0, it attacked and started use on server window 207, then locally released and requested an attack on the next input. That attack was suppressed. The arriving hit still met authoritative block and did 0.9 rather than 1.6 HP, followed by a new outgoing attack at 209. This illustrates the client/server distinction.
- Sneak occurred on 9.2% of selected sampled inputs versus 4.5% at initialization. Selected sampled sneak was only modestly concentrated near the target (10.0% versus 8.3% beyond 3.6 blocks). There is no evidence of deliberate sneak spacing or reach manipulation.
- Paired closed-loop ablations on the same sampled seeds moved wins from 74/96 to 78/96 with right-click suppressed and to 80/96 with sneak suppressed. Seed-cluster intervals for the changes were −6.9 to +15.2 and −2.1 to +15.4 points. The mechanics measurably affected exchanges. These outcomes do not establish a general win benefit or harm from either learned control.

### Pursuit, jumping and criticals

- On approach replays, mean first entry within a client-observed 3.4-block horizontal gap improved from 16.2 to 13.5 decisions greedy and 16.1 to 14.5 sampled. Learner-projected movement toward the target before entry rose from 0.167 to 0.242 blocks per decision greedy and 0.169 to 0.203 sampled. First accepted hits shifted from 14/48 to 36/48 greedy and 8/48 to 22/48 sampled. All policies entered range in these sampled fights. In greedy OpeningCrit seed `182302010`, seat 0, the selected policy landed first at tick 13 and won. V3 received an opening critical at tick 16 and lost.
- The HeldoutRetreat result does not establish sustained pursuit. In a phase-aware replay, the selected policy closed by at least 0.15 blocks in **0/4 greedy and 0/6 sampled** nonoverlapping five-decision windows while the opponent was visibly moving away and the gap exceeded four blocks. V3 closed in 0/22 and 0/42. Fewer separated retreat windows and stronger engagements are consistent with the wins. This test cannot exclude close pursuit inside the threshold or pursuit during unrepresented exits.
- The selected policy made 310 greedy and 394 sampled sprinting takeoffs, mostly during nearby combat. Only two sampled sprinting takeoffs occurred beyond 3.6 blocks and none in greedy. The evidence favors better grounded approach and reactive combat jumps over learned long-range sprint jumping.
- On grounded jump opportunities with displayed hurt time at least 8, takeoffs rose from 65.6% to 79.1% greedy and 63.2% to 80.3% sampled, while ordinary opportunities drew about 0.1% or fewer. This is strong evidence for hurt-timed jumping that builds on V3. It does not by itself establish knockback savings or intent to reset.
- Accepted criticals increased from 348/846 to 414/822 greedy and from 216/790 to 286/828 sampled. Sampled accepted critical overrides rose from 110 to 160. These are server-defined hits. The timing shows more effective counter-critical trading, without evidence that the learner independently planned opening criticals.

### Sprint, strafing, spacing and attacks

- Greedy accepted sprint bonuses increased from 36.9% to 54.3% overall. Sampled bonuses fell from 78.0% to 75.4% overall and rose from 78.0% to 84.2% in approach fights. Sprint often stayed latched locally across a C02. In sampled fights, an off-then-on sprint packet pair in the attack input and next three inputs occurred for 45.3% of V3 requests and 41.9% of selected requests. A forward break on the input following a C02 fell from 2.2% to 1.7%. This is evidence for sprint-state changes and improved use of sprint hits in some contexts. It does not show more deliberate W-tapping or attack-driven sprint resets.
- V3 held left about 99.9% greedy and 95.6% sampled. The selected policy used left/right on 11.6%/16.0% greedy and 23.3%/22.7% sampled, with 854 direct left-right reversals sampled versus V3's 66. It still selected forward on 97.8% of sampled inputs. This supports more varied lateral control and better gap entry, with little evidence for independent braking or stable distance-holding.
- Using three same-side accepted hits without an intervening opponent hit and with at most 20 ticks between hits, qualifying sequences fell from 84 to 70 greedy and from 56 to 48 sampled across 96 duels. This counts sequences, including multiple in one duel. Improved approach wins did not generalize to more maintained combos.
- Requested taps fell from 19.2 to 12.0 per simulated second greedy and from 16.5 to 12.5 sampled. The share requested beyond a client-observed 3.6-block horizontal gap fell from 39.6% to 21.0% greedy and 50.0% to 39.6% sampled. The threshold is a conservative range proxy. Overall sampled C02 per tap nevertheless fell from 39.2% to 33.8%, with taps during active use and aim errors among the remaining failures.

### Context sensitivity and late collapse

The selected policy responds to equipment and health features. Holding kinematics and recent inputs fixed, changing only own observed health from 6 to 18 HP changed the sampled attack distribution by mean total variation 0.246. Changing observed own or rival kit from light to heavy changed right-button distributions by 0.094 and 0.121, respectively. These are legal feature-value substitutions, including some combinations outside the joint replay distribution. They show sensitivity, without establishing that the resulting tactical changes are beneficial. The architecture supplies no RTT value. On expanded approach, sampled wins improved from 142/230 to 166/230 below 40 ms learner RTT, from 82/114 to 90/114 at 40–80, and from 26/40 to 30/40 at 80+. With a starting deficit of at least 2 HP, sampled wins rose from 50/110 to 68/110. These strata retain differences in opponent and geometry. They do not isolate intentional latency adaptation.

The last checkpoint won **0/48** full-diamond replays in each mode, timing out in 48 greedy and 44 sampled. In greedy its local block was active for 99.7% of inputs, forward was held 2.0%, and only 0.1% of tap requests produced a C02. It still won 40/48 approaches in each mode. A paired diagnostic kept the **actual full-diamond equipment, combat and timings** and showed both players' armor to the policy as the ordinary leather-top/diamond-bottom kit. Greedy rehearsal recovered to **42/48**, sampled to **20/48**, with zero timeouts. That establishes a strong armor-observation trigger for the collapse in this policy. It does not identify a single armor slot or prove why PPO learned the behavior.

The reward treats a timeout as a failure before discounting. At gamma 0.995, the same terminal penalty is weighted about 0.61 at tick 100 and 0.17 at tick 360. Delaying defeat can therefore remain attractive to the optimizer. This is a concrete hypothesis for the late blocking and stalling incentive. A matched objective ablation is needed to attribute the collapse to discounting.

## Sustained multiprocessing

| Measure | Result |
|---|---:|
| End-to-end with evaluation and checkpointing | 7,346 server ticks/s |
| Median logged update throughput, 10th–90th percentile | 7,690, 5,941–9,454 ticks/s |
| Collection and PPO only | 7,508 ticks/s |
| Collection wall time | 8,729 s, 86.9% |
| PPO wall time | 1,102 s, 11.0% |
| Remaining wall time | 216 s, 2.1% |

The previously stopped serial run logged a 3,194.5 ticks/s median over 5.50M ticks. The eight-worker overnight median is about 2.41× that figure, an indicative comparison across different trajectories and run phases. The short controlled screen measured 5,774 versus 3,008 ticks/s, **1.92×**, and returned a serial recommendation. Eight workers were used in the overnight run. Its sustained numbers include amortized process startup.

Accepted-cohort timers accumulated 22,078 simulator seconds, 4,435 inference seconds, 1,389 control seconds and 1,156 observation seconds across workers. Simulator advancement accounts for 76% and inference for 15% of these instrumented stage times. Effective stage work was about 3.3 worker-seconds per collection wall second. The logs exclude speculative cohorts, IPC and uninstrumented time from that calculation. They cannot distinguish idle worker time from discarded computation or data-transfer cost. Longer, stalled duels also coincided with a drop from about 8,202 collection-plus-PPO ticks/s near selection to 6,467 in the last interval. The next performance measurement should separately log accepted and discarded cohort work, transfer time and worker wait before changing the batching strategy.

## Next mixed-opponent curriculum

1. Retain frozen V3 as the reference and the 36.06M checkpoint as an approach specialist. Use both as candidate initializations in a bounded comparison. Leave the late checkpoint available for diagnosis.
2. Cross starting distance with equipment and health. Include full diamond at 7–10 blocks and mixed kits in close rehearsal. This breaks the association between full diamond and the close-rehearsal distribution. Mix pressure, critical openers, exits without guaranteed re-entry and close spacing opponents. Keep independent seed/latency pairs and an unseen counterstep variant.
3. Add frozen V3/V4 and the saved approach specialist initially as a minority of the opponent mix, alongside Max and Fixed. Give sampled close retention and timeout-by-kit explicit early diagnostics. Keep the promotion suite independent and require retention before any deployment.
4. Test a timeout objective that removes the discounted benefit of delaying defeat. Compare it with the existing objective under identical seeds. Measure timely engagement, incoming damage and unnecessary blocking alongside wins so better survival remains possible.
5. Keep sneak, right-click, movement and combat inputs independent. The prolonged sword blocking is a measured policy failure mode. The action ablations motivate better contexts and objectives before considering control changes.

The replay inputs were feed-forward client observations and seeded choices. Java and live-client behavior were outside this review. To export from the preserved archive again, choose a new review directory.

```sh
cd "$HOME/Desktop/Bedwars AI/SwordBot-rollout-mp"
../SwordBot/out/rl-venv/bin/python -B -m learning.bedwars_run_review \
  out/bedwars-overnight-mp-v1 out/bedwars-overnight-mp-review-rerun
```
