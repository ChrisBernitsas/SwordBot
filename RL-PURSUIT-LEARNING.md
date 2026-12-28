# Bounded pursuit-and-aim learning comparison

The short task begins 4.5–8 blocks apart and ends at the first opportunity to pick the fleeing opponent with the post-turn Survival ray, or 76 server ticks. The opponent never turns back to trade. Four opponents walk away, bend their path, diagonal-strafe, or sprint before slowing. An uninterrupted sprinter is a calibration control. The calibrated direct controller uses the same action bins as v3. We separately record ideal geometric reach in the authoritative pose, generated hits and accepted damage. Client and server poses can differ under tracker and transport delay, and a legal early hit can knock the opponent outside authoritative reach. A direct-control calibration with taps disabled measures physical closure separately.

The experiment compares frozen v3, targeted PPO from v3, and a short imitation warm start followed by the same sampled PPO. The two trainable arms each run two seeds at 25k and 50k server-tick milestones. About 27% of bouts rehearse Max or Fixed with the original duel reward. The short pursuit episodes reward reach recovery, client-visible closing progress and aim, with a time cost. Both arms keep the original action sizes and temperatures, independent per-tick controls, the same sampled PPO settings, and a fresh Adam optimizer at 0.0001. No action is forced. Model selection uses only development pursuit and Max/Fixed retention in both modes. Counterstep and the broader close, medium and long-distance matchups are held out until selection is complete.

The warm start uses 64 minibatches. Each takes 90 synthetic examples and six confidence-weighted human examples from sprint-enabled rounds 12–42. Simulated examples label five heads while leaving attack and jump unlabeled. Human examples carry at most 0.25 weight per head, omit sprint, jump and attacks, and weight the closest allowed net turn by its angular residual. Stable key snapshots approximate movement input. Round 43 onward is reserved for post-selection validation, so the human score measures agreement with approximate labels from later rounds of the same session. Both partitions come from the same live session. PPO uses simulated bouts exclusively.

Calibration, demonstration, training, development and final scenario seeds are disjoint. Pursuit evaluation continues after reach recovery to measure the next accepted hit and damage. The separately seeded broader suite uses the existing benchmark opponents and normal duel termination. Capped mean time to a pick charges 76 ticks for a failure. The training comparison is capped at 460 seconds total.

```sh
out/rl-venv/bin/python -B -m learning.pursuit_learning out/pursuit-learning-run
```

## Completed comparison

The direct reference recovered an attack pick in **24/24** cases for each walking, turning, strafing and slowing style. Median recovery ranged from 16.5 to 35.5 server ticks, depending on the style. Every catchable case produced accepted damage. With taps disabled, **all 96** cases also regained server-side geometric reach. The uninterrupted sprint control yielded **0/24** on both reach measures. In the attacking calibration, only two cases met geometric reach in the tick-end server poses. The early hits and ensuing knockback are a reason to keep that measure separate from the valid client pick and accepted damage.

The run finished in about four minutes and collected **201,525 PPO ticks**. It preserved the 25k and 50k checkpoints for four continuations plus both imitation-only snapshots. The demonstrations used **3,084 synthetic observations** and sampled from **379** human supplement examples. The separate human validation set had **296** examples. Frozen v3 matched its pinned hash after the run.

### Held-out short pursuits

Counts for trained arms pool the two seeds. Time is the mean number of server ticks until the first valid pick, with failures charged the full 76 ticks. The evaluation continues after a pick, so the damage column also tests whether the policy completes an attack.

| Policy | Sampled reach | Sampled accepted hit | Sampled capped time | Greedy reach | Greedy capped time |
|---|---:|---:|---:|---:|---:|
| Frozen v3 | 17/96 | 15/96 | 69.8 | 16/96 | 70.2 |
| Pursuit PPO only | 33/192 | 33/192 | 69.4 | 24/192 | 70.6 |
| Imitation followed by PPO | **88/192** | **85/192** | **60.7** | **122/192** | **53.4** |

Sampled aim recovery remained around four decisions, compared with 3.5 for frozen v3. The change was mainly in getting into range and converting that opportunity to damage. Sampled damage dealt in the short task rose from 0.43 HP per duel for v3 to about 0.96 HP after imitation and PPO. On development seeds, imitation alone recovered reach in 6/48 and 8/48 sampled bouts. At 50k that rose to 16/48 and 17/48. These results support the combined approach over the tested PPO-only budget. There was no synthetic-only imitation arm, so the gain cannot be attributed to the human examples. Agreement with the approximate held-out Lunar labels improved from 2.35 weighted negative log-likelihood for v3 to 1.68 and 1.76 for the two imitation models.

### Transfer and retention

On the broader suite's 7–10-block starts, sampled imitation models won **32/32** combined versus the original returning retreat, compared with frozen v3's **14/16**. They still recorded **0 sustained closures in 319 qualifying windows** on that slice and **0/315** on the alternate retreat. Against openers, their sampled scores were **12/32 grounded** and **10/32 critical**, compared with frozen v3's **8/16** and **6/16**. These small mirrored samples show improvement on the isolated skill and a better returning-retreat win score, with no consistent transfer to sustained pursuit or opening combat.

Only the PPO-only seed 113 checkpoint at 25k passed every development retention check. Both PPO-only finalists passed blind Max, Fixed and Counterstep retention. Neither imitation finalist cleared development retention at 25k or 50k, so both final evaluations were diagnostic. They passed the sampled blind retention checks and retained Max and Counterstep in both modes, but their greedy Fixed scores fell from **18/32** for frozen v3 to **12/32** and **10/32**. Keep frozen v3 for general combat.

**Promising approach:** the imitation warm start gave the strongest pursuit result. Before increasing budget, run a small synthetic-only warm-start control and test a close-range v3 behavior anchor during imitation so the useful far-range changes do not overwrite the trading policy. Keep the current replay split, use a new blind transfer set for any tuned candidate, and require both Fixed modes to retain strength. Evaluate reach and actual attack conversion separately from broader retreat wins. Every head stays independently selectable during PPO and play.

Run artifacts are preserved in `out/pursuit-learning-v1/`. The regression suite passed. This milestone ran only the bounded comparison.
