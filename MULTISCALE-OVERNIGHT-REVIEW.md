# Multiscale terrain overnight review

Run `out/multiscale-overnight-20270102-042602` used the radius-two grid and the appended multiscale residual. The run finished normally at update 3,683 after 5,093.3 seconds (1 h 24 min 53 s). A completed 180,996,096 additional decisions. B completed 30,001,152 at update 611 and froze there. Both stayed at Stage 1. The final bundle contains B's unchanged endpoint. All test banks below were generated offline. The promotion holdout stayed sealed. No training was launched for this review.

## Working gates and throughput

| Update | Actor | Flat | Platform | Elongated | Wide bridge | Contested edge | Single probe | Double probe | Repeated melee survival | Flat damage/click |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | A-low245 | 61.8% | 90.1% | 83.3% | 87.8% | 76.0% | 42/72 | 30/56 | 38/51 | .138 |
| 0 | B-low245 | 62.8% | 88.5% | 83.3% | 89.8% | 78.1% | 47/72 | 22/56 | 33/50 | .127 |
| 611 | A | 62.3% | 89.6% | 86.5% | 89.1% | 71.9% | 44/72 | 35/56 | 40/56 | .137 |
| 611 | B | 61.1% | 87.5% | 82.3% | 91.7% | 69.8% | 44/72 | 25/56 | 38/51 | .132 |
| 1,379 | A | 60.9% | 91.7% | 86.5% | 90.1% | 74.0% | 46/72 | 27/56 | 40/56 | .133 |
| 2,147 | A | 61.1% | 92.7% | 85.4% | 94.8% | 77.1% | 43/72 | 34/56 | 36/52 | .136 |
| 2,915 | A | 60.4% | 89.6% | 82.3% | 92.7% | 75.0% | 42/72 | 35/56 | 31/48 | .126 |
| 3,683 | A | 62.7% | 90.6% | 87.5% | 91.7% | 71.9% | 43/72 | 31/56 | 35/52 | .123 |

Scores give half credit for draws and timeouts. At update 611 A passed all progression criteria once. No later review provided the second consecutive pass. B missed the pilot continuation guard by losing 8.3 percentage points on the fixed contested bank, with a 7.5 point tolerance on 96 bouts. B also missed the separate double-impulse advancement criterion, but improved its repeated melee survival from 66.0% to 74.5%. B did not gate A.

A's four subsequent composite scores failed to improve on 611 by the required .01, ending training as configured. At 2,147 single-impulse recovery was 43/72 versus the required 44/72. At 2,915 repeated melee survival was 31/48 versus the required 32/48, and the single probe also failed. At the endpoint, lower click efficiency (11.2% below start) failed the continuation guard. The pursuit probe was saturated at 94–96/96 for A and 96/96 for B, so it had little power to distinguish improvements.

Run throughput was **41,426 combined learner decisions/s** including setup, evaluation, and checkpointing. Median active throughput was **43,429 decisions/s** and **44,089 server ticks/s**. It was 42,926 decisions/s with both learners active and 43,565 when A ran alone. Median collection and PPO wall time per update were 1.088 s and 1.200 s during two-lineage training, then .530 s and .597 s. Working gates took 189.4 seconds total. These are sustained rates from one run, with no concurrent radius-two control.

A completed 2,347,358 rounds and B 387,768. Each saw about 13.5% contested edge, 9% elongated, 9% ordinary platform, and 4.5% wide bridge, with the remainder bounded combat and flat rehearsal. Completed-round counts do not measure decisions spent close to an edge or recoverable double-hit exposure. The run had no scheduled ledge training.

## Recovery gate interpretation

The fixed isolated probe injects quantized velocity at time zero and again after 10 server ticks for the repeated case. The second pulse repeats the first vector regardless of whether an actual attack would be in reach, accepted, sprinting, or redirected. The peer stands still, attacks are suppressed, the player starts with no horizontal momentum, and success requires five final grounded ticks without voiding. Eligibility requires the idle control to void and the scripted inward control to recover. This measures whether a policy actively counters a reachable perturbation and is suitable as a mechanical regression and diagnostic.

Of 144 repeated cases, all idle controls voided and only 56 entered the scoreable set. Of those, 48 had a .4-block/tick dominant outward packet component and eight had .6. None of the roughly .9 cases survived the eligibility filter. A recovered 0/8 at .45 blocks in every eligible review including the start. At .85 blocks it improved from 4/8 to 6/8 at its four stronger recovery reviews. Performance varied more at 1.65 blocks (3–7/8). These results do not support a broad post-hit recovery improvement.

The practical-combat gate currently tags bouts with two applied outward S12 updates within 20 server ticks along the initial exposed axis. It measures whether the player avoids a void death by bout end. It has no edge-distance or landing requirement and includes early opponent elimination, so it cannot isolate redirection or recovery from merely retaining more support, denying further hits, or ending the fight. The pressure classification ignores other edges and a failed attempt to disengage before the first hit. The fresh confirmation also measures starting margin, pre-hit near-edge exposure, and post-impulse margin and grounded state. These are simulator diagnostics and never enter the policy input.

## Next bounded experiment

Run a matched **12M additional decisions per lineage per arm**, with independent seeds or a replication before treating small differences as decisive. Compare the original mix with a version that moves 10 percentage points of non-rehearsal assignments from bounded courts to contested terrain. Preserve the flat rehearsal floor, longer P4 fights, lower-CPS distribution, independently drawn latency and CPS, and self-play/historical mix. Widen the edge-start distribution from about half a block to 4.5 blocks. Cross start momentum, orientation, approach angle, kit and CPS rather than tying them to the same distance bucket.

Include real single attacks and contested two-hit opportunities with feasible reach and damage timing. Vary radial versus oblique impacts, edges versus corners, and opportunities to move inward before the first hit. Track all-start void rate and the rate of entering two-hit pressure, then report conditional survival and stable return to support within a defined window, stratified by pre-impact margin, outward velocity and inter-hit spacing. Compare the latter to idle and ordinary-input baselines. Keep the existing packet injection as a stress test. Stage gates should prioritize fresh contested bouts, unsafe voids and flat retention across two independent banks. A small optional ledge exposure can be gated independently of passing a narrow isolated stress threshold.

An observation-only knockback-redirection specialist is useful as a diagnostic and minority opponent if it demonstrates measurable improvements over a terrain-aware inward baseline. Give it visible terrain, own applied movement/velocity, and the opponent view. Compare diagonal inward steering, tangential landing, safe turn-back and when to stop pursuing near an edge. Use identical initial conditions for paired replay and report loss of offensive pressure as well as survival. Keep it outside the initial curriculum A/B to isolate the exposure change. Never give it scheduled future velocities or server-only state.

At the measured rate, 24M combined decisions per arm take about 9–10 active minutes. Two arms plus fresh holdouts, gate reviews and snapshots should take roughly 25–40 minutes before replication. This is an estimate from the completed run.

## Fresh matched evaluations

The screen included both original actors and six cuts, with a total of 7,200 sampled bouts. Its eight-seed block had uneven equipment-direction coverage, so use it to identify candidates. The independent confirmation used 7,920 bouts across another 12 scenario seeds, both client seats, and 6/12/30 CPS. Each equipment assignment occurs in three seed pairs, including mixed armor, P4 versus P4, P4 versus iron-wood and the reverse. Health, start aim and directional latency vary at fixed seeds. Contested starts varied from .55 to 4.5 blocks of margin, with the evaluated player exposed in both seats. Expect home-role differences on contested starts and other asymmetric scenarios. Matchups in the test bank use the scheduled Python reference, body-yaw targeting and the run's corrected blocking and unbreakable equipment profile.

The table puts each candidate against its **opposite-lineage Low245** reference, including both original actors as controls. Each cell is half-credit score and has 72 bouts. Timeouts were zero in this subset.

| Actor | Flat | Elongated | Wide bridge | Wide ledge | Contested edge |
| --- | ---: | ---: | ---: | ---: | ---: |
| A-low245 | 55.6% | 56.9% | 43.1% | 43.8% | 33.3% |
| A-611 | **56.9%** | 56.9% | 54.2% | 54.9% | 30.6% |
| A-2147 | 54.2% | 62.5% | 59.7% | 45.8% | 33.3% |
| A-3683 | 52.8% | **66.7%** | 59.7% | **60.4%** | 25.0% |
| B-low245 | 56.9% | 51.4% | 61.1% | **56.9%** | 34.7% |
| B-611 | 54.2% | 58.3% | **66.7%** | 52.1% | **37.5%** |

With **both** Low245 rivals weighted equally (144 bouts per cut and course), A-611 and A-3683 tied for flat at 79W/65L, and A-3683 led elongated at 91W/53L and wide bridge at 91W/52L/1D. B-611 was close on wide bridge at 90W/54L. A-2147 led wide ledge at 80W/60L/4D, with A-3683 close at 80W/63L/1D. B-611 led contested edge at 48W/96L; the learned opponents had the interior starting role in these bouts. No timeout occurred in the learned pairings. Against P4 and HumanReentryLive, sampled wide-bridge and ledge scores were generally above 92% at confirmation, so they provided little resolution there. Flat was more discriminating (66.3–69.4% for the multiscale cuts); A-3683 had seven timeouts in its 144 flat scripted bouts.

Use **A-611 for the first flat comparison**, **A-3683 on elongated platforms and bridges**, **A-2147 and A-3683 side by side on ledges**, and **B-611 as the independent bridge/edge candidate**. Keep Low245 as the controls. A-3683's matched gains against B-low245 were +9.7 points elongated, +16.7 bridge and +16.7 ledge. Nominal paired seed-bootstrap ranges were [+1.4, +19.4], [+2.8, +30.6] and [+4.2, +27.8] points, respectively. These are exploratory intervals from 12 clusters, without multiplicity adjustment. B's +5.6 bridge and +2.8 edge differences against A-low245 span zero. Flat and ledge ranks shift with the opponent; no flat promotion or ledge specialist is established. A-2915 had the highest learned contested score in the smaller screen (35.4%), but was not part of the second bank.

High-CPS flat retention was mixed on this independent bank. At 30 CPS versus the opposite Low245, A-low245 scored 54.2%, all three confirmed A cuts 50.0%, B-low245 54.2% and B-611 58.3% (24 bouts per cell). This is too small for a permanent high-CPS promotion decision.

### Edge positioning and redirection

The confirmation's opposite-lineage learned bouts spent 26.1% of pre-hit ticks inside 1.5 blocks of the exposed edge for A-low245, 24.6% for A-611, 26.5% for A-2147, and 28.6% for A-3683. B went from 23.3% to 21.5%. These shares stop at first accepted incoming damage or outward velocity and depend on contact timing. B spent slightly less pre-hit time exposed and A's endpoint more. The initial cold-start movement data do not establish a reliable proactive positioning gain.

Own voids in those 72 contested bouts were A 31→29/29/32 and B 30→27. For impulses already inside 1.5 blocks of the exposed boundary, the fraction with a grounded sample within 15 ticks and no observed center crossing of that boundary was A-low245 7/30, A-611 8/31, A-2147 6/26, A-3683 4/22, B-low245 15/38 and B-611 9/30. B fared better on overall repeated-pressure bout survival (40/70→43/70) while its near-edge impulse metric fell. A-3683 fared worse on the latter without improving repeated-pressure bout survival (36/67→36/68). These are event counts, with overlapping windows and outcome censoring. They do not establish deliberate knockback redirection. In the working bank A-611 reduced mean peak outward displacement within 10 ticks from .708 to .621 blocks per tagged impulse, while A-3683 was at .762. The result supports testing the early checkpoints separately from the endpoint.

## Observation ablations

Each intervention deletes input-channel contributions with the layout and all other learned weights held fixed. The local test removes the original radius-two branch. Medium removes both anchors' center support, 2–16-block samples and directional edge features. Far removes both anchors' 24/32/48/64-block samples. Opponent removes its entire appended anchor and therefore overlaps the range ablations. All support removes the appended branch. The resulting weights are temporary diagnostics and are never training initializers. This is a feature contribution test under possible distribution shift, not a retrained narrow-schema control.

The closed-loop bank had 4,320 fresh bouts at 12 CPS with P4 and HumanReentryLive, and 5,760 isolated probe cases across full actors, ablations and controls. The terrain-only columns below exclude flat and use 192 bouts per actor and intervention. Parentheses show own voids.

| Actor | Full | Without radius two | Without medium/edges | Without far | Without opponent anchor | Without appended branch |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A-611 | 94.3% (3) | 87.8% (12) | 94.8% (0) | 94.3% (2) | 95.1% (1) | 93.2% (3) |
| A-3683 | 94.5% (2) | 68.2% (52) | 93.2% (1) | 96.4% (0) | 95.3% (4) | 95.3% (4) |
| B-611 | 95.3% (2) | 92.2% (3) | 96.4% (1) | 95.8% (2) | 94.8% (2) | 94.8% (3) |

On identical full-policy rows in 120 additional bouts, removal of the original local branch changed at least one greedy head on 83–87% of nonflat decisions. Medium changed 36–63%, far 18–43%, and opponent 19–67%. Effects were strongest in aim distributions. For example, A-3683's average yaw total variation was .316 without the radius-two branch, .144 without medium and .068 without far. The combined multiscale branch also includes learned biases, so dropping it is distinct from ablations on its input slices.

On the independent double-impulse controls, full actors recovered 38/56 (A-611), 33/56 (A-3683), and 25/56 (B-611). Dropping the full multiscale branch yielded 37/56, 33/56, and 25/56. Removing only medium or opponent reduced recovery on A-3683 by three or five respectively, but the joint removal restored the original count. This pattern is consistent with interaction between features and the learned residual. The actors use all feature groups to change their choices, but only the original nearby grid provides a clear competitive/safety benefit in this panel. Terrain scores against these scripts have a ceiling, and many far rays terminate in known air. Longer varied approach routes, contested edges against learned peers, and deliberately hidden chunks would be better tests of the appended branch's utility. The static simulator assumes loaded terrain; live clients can observe unknown chunks.

## Localhost and authorized private-duel build

From the multiscale worktree with both games closed:

```bash
cd "$HOME/Desktop/Bedwars AI/SwordBot-multiscale"
bash scripts/multiscale-review-duel.sh server-only iB4NANA_ SplitSplat72
```

Join `127.0.0.1:25565` on both clients for zero added delay. For matched latency, use a second terminal in the same worktree:

```bash
../SwordBot/out/rl-venv/bin/python -B -m diagnostics.round_latency --human 20 20 --bot 20 20
```

Connect Lunar to port 25566 and OneClient to port 25567. Start recording with J and use the following commands from Lunar:

```text
/round kit human diamond-wood
/round kit bot diamond-wood
/round cps 12
/round latency bot random 20 100 0.5
/round start 8 terrain-a-final-sampled 0
```

Managed names are `terrain-a-mid` (A-2147), `terrain-a-final` (A-3683), `terrain-b-mid` (B-low245), and `terrain-b-final` (B-611). Change `-sampled` to `-greedy` for greedy inference. Set `SWORDBOT_MULTISCALE_A_MID=A-611` on the launcher command to put the flat comparison checkpoint in the A-mid slot. [Manual localhost terrain layouts](TERRAIN-EDGE-RESULTS.md) describe separate bridge and drop controls.

For a separate CompMC installation with OneClient closed:

```bash
cd "$HOME/Desktop/Bedwars AI/SwordBot-multiscale"
bash scripts/multiscale-review-duel.sh compmc-install
```

In the existing F12 menu select a `Multiscale terrain` checkpoint, mode, CPS and the authorized username. Use F8 when the existing exact-target private-duel guard confirms the matchup. The historical catalog, manual activation and automatic safety disarm are unchanged. The reviewed private-duel JAR is built locally. No public connection, automated match, recording, or profile installation was performed during this review.

Java/Python inference fixtures for the four new exports and B-low245 matched at 1, 10 and 30 CPS in both greedy and sampled inference on flat, bridge and ledge inputs. The maximum feature error was zero and maximum logit error was 7.63e-6. The 317-test physics and Java suite passed, including native/Python multiscale parity, and the pinned 1.8.9 diagnostic agent compiled. New checkpoints have no live gameplay validation yet.

## Reproduce the offline review

Use `learning.multiscale_review` with `screen --pairs 8`, `confirm --pairs 12 --labels A-low245 B-low245 A-611 A-2147 A-3683 B-611`, and `ablate --pairs 12 --labels A-611 B-611 A-3683`. After the phase name pass the completed run, `../SwordBot-terrain-fall/out/terrain-cps-wide-p1`, then a fresh output directory before the options. The published confirmation was split across indices 144–151 and 152–155 to balance equipment. An interrupted partial confirmation is excluded. Each panel stores its seed, exact exported checkpoint hashes and individual results.

The completed local tables are under `out/multiscale-review-report`, including full working curves, per-rival/CPS counts and paired ablation contrasts. `learning.multiscale_review_report` generates these CSVs and checks completeness and duplicate keys. `learning.multiscale_feature_use` generates the fixed-row action effect audit. New raw evaluation data, JARs and model weights remain local.
