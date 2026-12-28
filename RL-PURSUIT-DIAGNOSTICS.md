# Pursuit and early retention diagnostics

Frozen v3 remains the baseline. This milestone uses the earlier engagement seeds for a direct-pursuit reference and a paired return ablation. A separate micro-probe compares rehearsal frequency and early checkpoints. It does not repeat the 20-minute continuation.

## Protocol

- The direct controller reads its own applied position, rotation and the visible opponent. It chooses the nearest existing mouse-count bins, pushes forward and sprints when facing within 55° after that turn, and taps only when its post-turn Survival ray picks the opponent. It does not jump or strafe. This is an offline reference controller. It is not a constraint on any learned policy.
- Reuse the original training-style `CatchableRetreat` development cases and final `HeldoutRetreat` and full-speed `Retreat` cases. At 7–10 blocks compare the same scenarios with and without voluntary re-entry. A waiting ablation drops travel and tapping during the scripted retreat phase, then uses the same fighting controller on return. That phase label belongs to the experiment. The direct reference and frozen v3 policies do not see it. The stay-away rival keeps fleeing until the round cap after the first retreat. The temporary walking period and all movement mechanics are identical until the normal return would begin.
- Sustained closure still means at least 0.15 blocks over five consecutive qualifying server ticks, with prior gap at least four blocks and the opponent moving away more than 0.05 blocks/tick. Also count first contacts back within 3.4 blocks before voluntary return. Accepted attacks with the rival in the retreat phase can occur at the beginning of the exit, before the measured gap has reached four blocks.
- The micro-probe uses two seeds per arm, frozen v3 weights, the original reward and sampled PPO, independent discrete heads, and equal checkpoints near 50,000 and 100,000 server ticks per arm/seed. The 15% and 27% arms differ only in the probability of rehearsal within the close-distance band (50% and 90%, respectively). Retention uses Max and Fixed on development seeds in both greedy and sampled modes. Prefer eligible development checkpoints, then the preexisting engagement score. If both points fail, evaluate the stronger point for diagnosis and report the failure. Counterstep and the alternate retreat only appear on new blind seeds. The micro-probe caps total runtime at seven minutes and does not continue training automatically.

```sh
python3 -B -m learning.pursuit_probe out/pursuit-measurements
out/rl-venv/bin/python -B -m learning.rehearsal_probe out/rehearsal-measurements
```

## Direct pursuit and voluntary re-entry

The 384-duel probe reused the existing scenarios. These are the primary 7–10-block cells.

| Retreat style | Direct wins / rounds | Direct sustained closures | Direct contacts before return, after crossing out past four blocks |
|---|---:|---:|---:|
| Original full-speed retreat | 48/48 | 2/154 windows | 0/142 excursions |
| Training catchable, 10–16 walk ticks | 16/16 | 0/48 windows | 0/46 excursions |
| Held-out catchable, 6–9 walk ticks | 48/48 | 4/156 windows | 0/146 excursions |

Frozen sampled v3 previously closed 1/560 sustained windows in those same held-out catchable scenarios, and won 46/48. The direct reference establishes that the five-tick threshold is physically attainable. It also shows how rarely the returning benchmark produces sustained closure. Its 2.6% direct reference rate falls below the previous five-percentage-point improvement gate over v3. This controller is a useful reference, not an optimal intercept solver.

| Held-out catchable condition | Direct wins | Direct timeouts | Waiting wins | Waiting timeouts | Mean direct / waiting task return |
|---|---:|---:|---:|---:|---:|
| Voluntary return | 48/48 | 0 | 2/48 | 42 | +1.19 / −0.95 |
| Stays away | 0/48 | 48 | 0/48 | 48 | −1.16 / −1.27 |

The training-style cases showed the same pattern. With return enabled, direct won 16/16 and waiting won 2/16 with 14 timeouts. With return disabled, both timed out in all 16. The stay-away ablation yielded more sustained windows for direct pursuit (78/994 training-style, 200/2,694 held-out) and none for waiting. Those counts include the longer flee period. The direct controller still never regained contact after an excursion crossed four blocks. The return ablation changes the duel horizon spent fleeing, and the waiting ablation deliberately suppresses both movement and taps during the tagged retreat. The results do not isolate a value for one movement head.

Voluntary return does not make waiting equivalent to chasing. It does allow v3 to accumulate wins through later close-range trades without meeting the sustained pursuit metric. Removing return alone made the round win signal uninformative in these cases. A pursuit task should terminate on reacquisition while the target is still moving away and should first be calibrated against a direct reference on scenarios it can actually finish.

## Selective imitation from the saved human rounds

An availability check on the sprint-enabled Lunar traces found **676** consecutive tick pairs across 46 rounds with focus, no menu, no own recent hurt or blocking, both own poses grounded, visible target, and a 4–8-block starting gap. Forward was held on 620 of the sampled end ticks. Net body-yaw and pitch changes fit the current turn limits on 658 pairs, and both deltas were within 0.6° of an available mouse-count bin on 509. These are candidate frame pairs rather than demonstrations of intent or confirmed input timing. The recorder logs attack/use edges and end-tick movement key states, but no exact per-frame mouse motion or complete movement-key edge stream. Net turning can contain several input samples or arrive on a different tick than the earliest observation.

For a future dataset, start with short, contiguous approach and aim-recovery clips. Hold out whole rounds, sessions and opponent styles before selecting windows. Rebuild features from client-visible prefixes only, use prior client ticks as observations, and keep server trace hits, knockback and outcomes exclusively for auditing or selecting clips. Label movement keys with known timing, mask doubtful same-tick alignments and out-of-bin turns, and use net mouse changes only as confidence-weighted targets. Keep sprint-toggle and sword-use episodes distinct, since held sprint keys, effective sprint and blocking intent differ. Skip attack labels in the first pursuit bootstrap, retain misses for honest evaluation, and avoid biasing the dataset toward successful hits only. Use mirrored scenarios and a later-session validation split to check that any behavior cloning generalizes beyond these demonstrations.

## Short rehearsal comparison

The micro-probe used **400,634 server ticks** across both arms and both seeds. It finished in about five minutes including evaluation. Three of four early checkpoints near 50,000 ticks met both development retention gates in both modes, compared with two of four near 100,000. The earlier checkpoint saved the 15% arm for seed 271 after its sampled Fixed score fell from 28/32 to 22/32 between checkpoints. The 100,000-tick point was selected in the other three cases. Seed 823 in the 27% arm failed development retention at both points, so its blind evaluation was diagnostic only.

| Close-range rehearsal | Seed | Selected ticks (approx.) | Blind Fixed wins, greedy / sampled (of 48 each) | Blind retention | Sampled opening crit wins (of 32) | Sampled sustained pursuit |
|---|---:|---:|---:|---|---:|---:|
| Frozen v3 | — | — | 28 / 40 | Reference | 7 | 0/466 |
| 15% | 271 | 50k | 24 / 37 | Failed greedy Fixed | 14 | 0/430 |
| 15% | 823 | 100k | 36 / 36 | Failed sampled Fixed | 11 | 0/416 |
| 27% | 271 | 100k | 32 / 41 | Passed all | 15 | 0/427 |
| 27% | 823 | 100k | 20 / 37 | Failed greedy Fixed | 14 | 0/395 |

Every trained checkpoint retained Max and Counterstep within tolerance in both modes. More rehearsal produced the only all-retention passer, but the second seed still lost Fixed strength. Neither stronger rehearsal nor earlier selection produced sustained pursuit. These two seeds are evidence for keeping both safeguards in a follow-up, with no basis for treating either as sufficient. The previous longer run amplifies the reason for early selection. Its only development retention passer was around 635,000 ticks, and it still failed sampled Max and Counterstep on blind seeds.

## Recommended next experiment

1. Create a short pursuit-and-aim task that begins during a retreat, with a 4.5–8-block gap and a rival that keeps moving away for the entire window. Use ordinary walk, diagonal exit or sprint bursts with enough closing opportunity. Calibrate it with the direct controller across facing, speed and latency before learning. Require frequent recovery to Survival reach while the opponent is still fleeing. Measure contact time, radial closure, aim recovery and false taps. Include non-catchable controls for calibration and keep their scores separate.
2. Start from frozen v3. Compare a small standalone pursuit curriculum to a brief imitation warm start using client-visible simulated pursuit observations. For imitation, label only confident movement, sprint and aim decisions on the approach frames, then refine with sampled PPO. The policy remains a single model with independent per-tick heads. Jump and attack remain available, and no teacher decisions are forced during evaluation, refinement or eventual play.
3. Begin with 27% close-range rehearsal and evaluate at or before 50,000 and 100,000 server ticks, retaining earlier snapshots whenever they lead on the development gate. Keep Max and Fixed checks in both modes, and Counterstep plus novel targets in a fresh held-out final suite. Keep frozen v3 if no checkpoint improves catchable pursuit and passes all retention gates. Do not repeat the previous long engagement schedule.

Local data remain under `out/pursuit-probe-final/` and `out/rehearsal-probe-v1/`. Frozen v3 still matches its pinned SHA-256. Regression and targeted checks passed. No training beyond the matched micro-probe was launched.
