# Terrain exposure and CPS follow-up

## Matched terrain comparison

The three arms initialize A at overnight iteration 9,683 and B at 5,062,
including both optimizers and the privileged critic. The exact budget is
12,042,240 additional learner decisions per lineage per arm. All arms use
vanilla damage and movement, corrected blocking, unbreakable equipment,
independently randomized legacy CPS caps, identical opponent sampling
rules, and 10% dedicated flat rehearsal. All other bouts use the selected
terrain distribution.

| Arm | Bounded flat | Centered platform | Contested edge | Wide bridge |
|---|---:|---:|---:|---:|
| Control | 90% | 10% | 0% | 0% |
| Centered | 70% | 25% | 0% | 5% |
| Contested | 70% | 10% | 15% | 5% |

The lottery keeps the same seed between arms. Policies and episode lengths
diverge, so the fights that actually finish within a fragment or arm can
differ. Completed fights by course are recorded separately from assignment
probabilities. In the contested arm, which seat starts exposed is sampled
independently of the learner seat.

## Training completion

All three arms reached 12,042,240 decisions per lineage at iteration 245.
The table reports aggregate A+B decisions per second. Wall throughput
includes pool setup, checkpointing and the small working evaluations.
Active throughput is the median round. The control overlapped briefly
with the first regression pass.

| Arm | Trainer wall time | Wall decisions/s | Median active decisions/s | A/B completed terrain bouts |
|---|---:|---:|---:|---:|
| Control | 8:11 | 49,068 | 53,571 | 8,165 / 8,373 |
| Centered | 8:48 | 45,655 | 48,479 | 39,801 / 39,860 |
| Contested | 8:49 | 45,541 | 48,159 | 40,251 / 40,383 |

Completed terrain bouts accounted for 9.0% of control finishes and 26.9%
of finishes in each higher-exposure arm. The contested arm completed
20,202 edge bouts for A and 20,233 for B. Rehearsal and bounded court
finishes are counted separately. The trainer logged 72,253,440 learner
decisions across both lineages and all arms in 25:47.

## Evaluation and advancement

The common development bank uses seed 215402000, A223, B223, P4 and
HumanReentryLive, and both seats. Each checkpoint plays 192 bouts per
course and cap. Flat gets 6, 12 and 30 CPS. Platform, contested edge and
wide bridge get 12 CPS. Frozen initializers and every arm at 6,291,456
and 12,042,240 decisions use this bank. Terrain layouts, starting geometry,
latency, equipment and policy draws match across checkpoints. On contested
edges the evaluated player starts exposed in both mirrored seats. Each
checkpoint also runs 144 single and 144 double synthetic impulses with
idle and inward controls for calibration.

The report shows wins, losses, timeouts and draws separately. Competitive
score gives half credit for draws and timeouts. Reported combo initiations
require two consecutive accepted hits with no intervening opponent hit,
within 20 server ticks. Interruptions require an accepted hit against a
current opponent combo of at least two. Pursuit closure is the fraction of
frames with more than 0.02 blocks of gap closure when the opponent is
moving away from a gap of at least four blocks. Damage per click uses
dispatched attack taps as the denominator. Long-range actions are proxies
for action efficiency. A tap, jump, block, sneak or turn can be tactically
useful in context. The absence of recent melee impulses is a timing
classification for voids.

The recovery metric for ordinary combat counts bouts with two applied
outward velocity packets 1–20 server ticks apart. It reports avoidance of
void elimination, including bouts lost on health, and maximum outward
displacement during the ten ticks after impulses. Both samples are
conditional on combat and policy behavior. The diagnostic injects a
second packet independent of hit admission, so it provides a different
controlled measurement.

Each lineage has its own progression decision. Require low-CPS flat
retention within five percentage points, each flat cap within 8.33 points,
and each low-CPS opponent within 25 points of initialization. Require
contested-edge score of at least 55%, own edge void rate at most 25%,
at least 65% avoidance of void elimination after repeated outward melee
impulses in at least 60 bouts, and own wide-bridge void rate at most 10%.
Confirm on a second development bank before adding ledges or more
difficult crossings. Keep the layout fixed within each matched arm.

## Fixed-bank learning curves

Scores are percentages. Void counts are out of 192 bouts per course.
Repeat survival is measured only in eligible outward-melee bouts.

| Lineage and checkpoint | Flat 6 / 12 / 30 | Platform | Edge | Edge voids | Repeat survival | Wide bridge | Bridge voids |
|---|---:|---:|---:|---:|---:|---:|---:|
| A-start | 78.1 / 74.7 / 72.9 | 83.9 | 71.9 | 36 | 67/103 | 85.4 | 9 |
| A-control-mid | 76.3 / 72.7 / 74.5 | 87.0 | 67.2 | 44 | 60/101 | 89.1 | 15 |
| A-control-end | 75.5 / 76.0 / 72.4 | 84.9 | 64.6 | 58 | 48/104 | 81.8 | 19 |
| A-centered-mid | 78.6 / 75.0 / 75.0 | 89.1 | 72.9 | 37 | 63/100 | 83.1 | 16 |
| A-centered-end | 75.0 / 75.0 / 74.5 | 90.1 | 70.3 | 38 | 60/98 | 84.9 | 15 |
| A-contested-mid | 79.2 / 77.1 / 75.5 | 87.5 | 74.2 | 32 | 70/101 | 86.5 | 10 |
| A-contested-end | 77.6 / 77.1 / 74.0 | 88.0 | 72.4 | 36 | 72/108 | 88.8 | 5 |
| B-start | 79.2 / 75.0 / 74.0 | 81.2 | 68.8 | 42 | 63/104 | 84.6 | 18 |
| B-control-mid | 78.6 / 75.5 / 72.9 | 86.5 | 69.8 | 41 | 63/102 | 80.5 | 23 |
| B-control-end | 75.0 / 74.0 / 74.5 | 83.3 | 72.4 | 34 | 69/99 | 84.4 | 17 |
| B-centered-mid | 74.0 / 71.9 / 73.4 | 87.5 | 72.4 | 33 | 72/104 | 89.6 | 5 |
| B-centered-end | 77.1 / 75.0 / 71.9 | 89.1 | 74.5 | 40 | 60/99 | 85.7 | 12 |
| B-contested-mid | 75.5 / 75.5 / 76.6 | 88.0 | 76.6 | 31 | 66/96 | 86.7 | 10 |
| B-contested-end | 81.0 / 78.1 / 74.5 | 88.0 | 75.5 | 30 | 71/100 | 87.2 | 7 |

All checkpoints cleared the sampled flat retention thresholds on this
bank. The centered arm favored centered platform play. A-centered-end
scored 90.1% there and B-centered-mid scored 89.6% on wide bridges.
The contested arm had the most consistent edge results across lineages
and checkpoints. Compared with the control endpoint, contested-end edge
score rose 7.8 points for A and 3.1 for B. Paired, seed-clustered nominal
intervals were +0.7 to +14.9 and −2.1 to +8.3 points respectively.
These intervals describe the evaluation seeds for one trained pair
per arm. Training-seed variance remains unknown.

Repeat survival after ordinary outward hits favored the contested arm.
A rose from 48/104 at the control endpoint to 72/108. B rose from
69/99 to 71/100. Against the initializers, mean peak outward displacement
per measured impulse fell from 0.878 blocks to 0.770 at A-contested-mid
and 0.752 at A-contested-end, and from 0.893 to 0.743 at B-contested-end.
These are descriptive differences that combine steering, incoming impulse
sizes, follow-up hits and melee outcomes. The synthetic double-impulse
probe showed only 30→31 recovered trials for A at midpoint and 28→26 for
B at endpoint, each out of 56 calibrated trials. The larger gains are in
ordinary melee, where either fighter can interrupt the exchange.

| Flat behavior, pooled across CPS | A start | A contested mid | A contested end | B start | B contested end |
|---|---:|---:|---:|---:|---:|
| Damage per tap | .184 | .195 | .214 | .186 | .201 |
| Accepted hits per tap | .087 | .094 | .102 | .089 | .095 |
| Taps beyond 3.6 blocks | 54.1% | 50.8% | 48.4% | 52.9% | 50.1% |
| Pursuit gap closure | 17.9% | 19.7% | 21.1% | 18.2% | 20.1% |
| Combo starts | 799 | 832 | 812 | 840 | 896 |
| Combo interruptions | 322 | 296 | 324 | 305 | 290 |
| Grounded jumps at ≥6 blocks | 13.4% | 18.4% | 17.6% | 28.6% | 23.2% |

Far blocking input and sneaking declined on flat terrain. Far blocking
input went from 11.5% to 0.9% for A and 6.8% to 0.6% for B at the
contested endpoints. Beyond six blocks, upward aim fell from 12.1% to
9.3% and from 20.9% to 14.3% respectively. Yaw commands over 27 degrees
fell from 2.4% to 0.3% of flat decisions for A and from 0.8% to 0.3%
for B. Edge upward aim increased in both. A's extra long-range jumps and
B's lower pursuit jump rate leave sprint-jump pursuit unconfirmed.
Combo interruption counts on flat terrain were mixed, while both
contested endpoints increased them on the wide bridge.

The full evaluation contains 16,128 bouts and 4,608 impulse probes.
`out/terrain-edge-p1-review` contains raw outcomes, per-rival and
aggregate cells, seed-paired contrasts, iteration 0 and 245 working
evaluation curves, and checkpoint hashes. Midpoints in the table are
at iteration 128. The fixed bank is separate from the working evaluations
and the sealed final promotion holdout.

## Independent confirmation and selection

A second development bank used seed 215505000 with the same setup. It ran
5,760 bouts and 2,016 impulse probes. The selected checkpoints are the
contested endpoints for both lineages, saved in
`out/terrain-edge-contested-p1/archive/round-00245.pt`. Exported actors
and hashes are in `out/terrain-edge-p1-confirm`.

| Checkpoint | Flat 6 / 12 / 30 | Edge | Edge voids | Repeat survival | Wide bridge | Bridge voids |
|---|---:|---:|---:|---:|---:|---:|
| A-start | 75.5 / 75.0 / 70.3 | 67.7 | 51 | 61/108 | 84.1 | 18 |
| A-contested-mid | 77.6 / 77.1 / 76.8 | 69.0 | 45 | 63/103 | 87.0 | 13 |
| A-contested-end | 77.1 / 77.6 / 73.4 | 71.4 | 43 | 62/100 | 91.1 | 7 |
| B-start | 72.7 / 79.2 / 74.0 | 67.2 | 49 | 59/104 | 82.8 | 13 |
| B-contested-end | 77.6 / 76.0 / 75.0 | 72.4 | 38 | 72/107 | 89.3 | 6 |

A's endpoint offers the stronger bridge result across both banks, with
better damage per tap and pursuit closure on the first. Keep A's midpoint
as the high-CPS flat reference. A's repeat survival fell below 65% in the
second bank at both cuts. Keep A at the contested platform and wide-bridge
mix. B's endpoint passed every criterion on both banks, with repeat
survival of 71/100 and 72/107. B qualifies for Stage 2's small ledge share
and continued wide bridges after the matched CPS experiment. Keep the
terrain mix fixed for both CPS arms. Narrow bridges remain outside this
progression decision.

Across the two banks, A's contested endpoint lost 79 edge bouts to the
void versus 87 for its initializer, and 12 wide-bridge bouts versus 27.
B's endpoint lost 68 versus 91 at the edge and 13 versus 31 on wide
bridges. Each comparison has 384 bouts per course and uses the same
opponents and seeds. Stronger bridge play and lower outward displacement
support continuing contested exposure. Evidence for deliberate redirection
and stable repeat recovery is narrower.

## Prepared CPS comparison

The next comparison can initialize full actor, critic and optimizer
states from separate selected arms and cuts. Both arms use the same
terrain configuration for each lineage, frozen reference set, seeds,
12,042,240-decision budget, three-press per-tick ceiling and rolling
one-second enforcement. The mean assigned cap falls from 22.65 to 13.40 CPS.
Each player's cap uses an independent salted
random stream at reset. The control retains 50% at 30 CPS, 30% uniform
at 12–29 and 20% uniform at 4–11. The candidate samples uniformly within
each selected band.

| Integer CPS caps | Weight |
|---|---:|
| 1–3 | 5% |
| 4–7 | 20% |
| 8–11 | 25% |
| 12–19 | 30% |
| 20–29 | 15% |
| 30 | 5% |

For this comparison both arms also enforce assigned limits on scripted
and legacy references at dispatch, with identical rolling windows.
Their requested controller actions and click timing otherwise remain
intact. Modern policies keep the native per-player masks and observe
their remaining budget. Right-click controls keep their existing item-use
semantics. Historically capped V2 opponents and uncapped legacy/scripted
opponents remain the default when the experiment flag is absent.

The extra fixed panel evaluates all eight previous caps, asymmetric
own/opponent pairs 1/30, 4/30, 6/20 and 12/30 in both directions, and
crosses ordinary equipment with equal and asymmetric Protection IV
diamond kits. Each comparison cell shares scenario seeds and roles.
Use the final promotion holdout only after selecting a candidate.

The two no-write previews were verified against the actual selected
checkpoints. Their manifests differ only in CPS profile, CPS distribution,
and output path. They are saved in `out/terrain-edge-p1-logs`.
The following are previews and leave the experiment pending review.

```sh
cd "$HOME/Desktop/Bedwars AI/SwordBot-terrain-fall"
for variant in legacy wide; do
  bash scripts/terrain-cps-pilot.sh preview "$variant" \
    "out/terrain-cps-$variant-p1" contested 245 contested 245 9270197
done
```

After approval, use the same invocation with `launch` in place of
`preview`. At the terrain pilot's throughput, budget roughly nine minutes
per arm before independent evaluation. Reference CPS enforcement adds
dispatch work, so this is an estimate. To evaluate both completed CPS
arms on a fresh bank, use:

```sh
PY=../SwordBot/out/rl-venv/bin/python
LEG=out/terrain-cps-legacy-p1
WIDE=out/terrain-cps-wide-p1
DEST=out/terrain-cps-p1-review
"$PY" -B -m learning.terrain_edge_comparison "$LEG" "$DEST" \
  --cut A-start 0 --cut B-start 0 \
  --cut A-legacy-end 245 --cut B-legacy-end 245 \
  --candidate "$WIDE" A-wide-end 245 --candidate "$WIDE" B-wide-end 245 \
  --seed 215701000 --pairs 24 --workers 8 --cps-panel --skip-probes
"$PY" -B -m learning.terrain_pilot_report "$DEST" --cps-only
```

`duels.jsonl` retains terrain and standard flat outcomes. `cps-cells.csv`
summarizes the cap crosses and equipment strata. Use it to compare
competitive results, click efficiency and behavior at the low end and at
30 CPS. Original checkpoints, captures and the promotion holdout were
preserved. The regression suite passed 305 tests plus six targeted
terrain gate and assignment tests. A synthetic Python/native trajectory
test covered scripted saturation under one- and three-CPS limits.
