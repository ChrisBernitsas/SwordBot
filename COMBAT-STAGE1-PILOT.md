# Wide-platform Stage 1 pilot

## Admission and selection

The independent development bank compared A-q2 and B-final with update 576
and the final update 611 from [Stage 0](COMBAT-STAGE0-PILOT.md). Each checkpoint
played 96 sampled flat bouts per cap at 6, 12 and 30 CPS. The 96 bouts cover four
fixed opponents (A223, B223, P4, HumanReentryLive) with 12 seed pairs and both
seats. Equipment, separation and asymmetric delays cross the bank, and the
same cases were used for each checkpoint. A separate 96-bout platform panel
uses 12 CPS and three unseen platform geometries. All cases are development
evaluation, separate from the sealed promotion holdout.

The preregistered admission rule allows a loss of at most 5 percentage points
pooled at 6 and 12 CPS, 8⅓ points at any one cap, and 25 points against any
single rival pooled across the low caps. These are observed retention
tolerances for a short pilot. The sample does not establish statistical
equivalence.

| Candidate | Flat 6 CPS | Flat 12 CPS | Flat 30 CPS | Pooled low-CPS change | Admitted |
|---|---:|---:|---:|---:|---:|
| A-q2 | 81.3% | 80.2% | 74.0% | Reference | — |
| A-576 | 74.0% | 79.2% | 72.9% | −4.17 pp | Yes |
| A-611 | 77.1% | 74.0% | 77.1% | −5.21 pp | No |
| B-final | 77.1% | 74.0% | 70.8% | Reference | — |
| B-576 | 79.2% | 78.1% | 74.0% | +3.13 pp | Yes |
| B-611 | 77.1% | 79.2% | 78.1% | +2.60 pp | Yes |

The selection kept the full update-576 checkpoint for both lineages. A-576
was the sole A pass. B-576 had zero void exits without a recent received
velocity update in 96 platform bouts, versus two for B-611. Both recovered
all eight impulse cases where the inward control survived and idle fell.
B-576's choice reflects the platform emphasis. B-611 scored higher on the
platform duel panel (80.2% versus 76.0%) and at 30 CPS on flat ground.

The verified admission results are in `out/stage1-admission-verified`.
The preliminary capture is preserved in `out/stage1-admission`. The rerun
corrected the inward calibration's X-axis yaw and exact platform widths.
All flat rows matched across the two runs. Only the verified platform and
impulse rows informed selection.

## Pilot setup

The Stage 1 pilot uses the existing 90% bounded flats / 10% wide platforms
draw among non-rehearsal assignments. The dedicated flat rehearsal,
independent lineages and latency, weighted variable CPS, historical and
specialist opponents, and variable Bedwars equipment continue. Combat uses
vanilla coefficients, unbreakable swords and corrected blocking synchronization.
The starting actor, critic and optimizers load from the selected full bundles.
The launcher now preserves already archived source names when continuing from a
resident pilot. The shard preflight exercised 28 administrative cuts, matched
log probabilities to within `4.77e-6` and reproduced the resumed optimizer update.

The pilot was capped at 12,042,240 decisions per lineage and 20 wall-clock minutes.
It used independent arena and evaluation seeds. No bridge, ledge or other narrow
terrain enters training.

```sh
PY=../SwordBot/out/rl-venv/bin/python
ART=../SwordBot-native-tracker/out
RUN=out/next-combat-stage1
"$PY" -B -m learning.resident_league_v2 \
  "$ART/sustained-v2-native-overnight-20261230-b" "$RUN" \
  --artifact-root ../SwordBot-native-tracker \
  --resident-source out/next-combat-stage0 --resident-cuts 576 576 \
  --library out/wave-terrain-abi12.so --profile vanilla \
  --terrain-stage 1 --terrain-radius 2 --terrain-limit 1800 \
  --enchanted-kits --p4-script-weight 3 --terrain-panel \
  --unbreakable-equipment --synchronize-blocking \
  --width 1536 --length 32 --workers 6 --threads 4 --seed 7728413 \
  --eval-seed 2057105000 --eval-pairs 2 --eval-every 128 --checkpoint-every 64 \
  --decisions 12042240 --seconds 1200
```

## Independent endpoint review

The final comparison uses a second set of unseen scenario seeds for the
frozen originals, the selected starts and the Stage 1 endpoints. The platform
layouts include unseen 12×17, 19×13, and 16×16 rectangles and vary approach axis.
A void exit is attributed a recent impulse when an applied velocity packet is
within 15 server ticks before the first drop below deck height or within two
ticks after it. “No recent impulse” is a proxy for unforced exits. Position
pressure, an older hit, or collision can still contribute.

The separate recovery control delivers an S12 through the normal simulated
inbound queue. Both seats, the axis, direction, distance to the edge, clock
phases and asymmetric links vary. The endpoint bank also varies starting
heading, tangential velocity, vertical velocity and horizontal impulse. The actor starts responding when the packet
is applied. Taps are suppressed only in this isolated control, so it measures
movement redirection from a common impulse rather than sprint-attack damping.
The idle and inward controls use the same scenario. “Calibrated recoverable”
means idle crossed the void plane and the inward controller finished with
at least five grounded server ticks. This calibration gives a sufficient
condition for recoverability. It is not an upper bound on what a policy can save.
Measured redirection is the reduction in peak outward displacement from the
same idle trajectory. Ordinary platform bouts preserve all policy actions.

Before introducing narrow bridges, require each candidate to recover at least
60% of a calibrated sample of at least 24 cases, stay at or below 5% no-recent-
impulse self-voids across 96 or more independent platform bouts, and retain
low-CPS strength under the same flat gate. Keep an independent bank for any
future final promotion.

## Results

The pilot reached the exact budget at update 245 in **10m 45s**. Native
collection plus PPO averaged **51,109 learner decisions/s** and **51,674
server ticks/s** across both lineages. End-to-end throughput was **37,357
learner decisions/s**, including working evaluations and checkpointing. Maximum
logged rollout-to-learner log-probability error was `5.72e-6`. The source and
saved start match exactly for both actors, critics, optimizers, scene RNGs and
counters. The original frozen source archive aliases were preserved.

The fixed-opponent working curves at updates 0, 128 and 245 were 69.6 → 71.5 →
70.6% for A and 69.0 → 74.0 → 69.4% for B on flat courts. On the mixed working
court panel they were 68.8 → 68.8 → 65.6% and 66.3 → 66.9 → 71.3%. The curves
exclude the changing peer. The mixed evaluation had a small set of platform
scenarios, so the fresh platform comparison below is the terrain decision panel.

### Flat retention

Each entry is outright wins out of 96 on the fresh endpoint bank. These cells
had no draws or timeouts.

| Policy | 6 CPS | 12 CPS | 30 CPS | Change at 6/12 CPS vs original |
|---|---:|---:|---:|---:|
| A-q2 | 79 | 81 | 79 | Reference |
| A-576 | 76 | 73 | 74 | −5.73 pp |
| A Stage 1 | 74 | 72 | 75 | −7.29 pp |
| B-final | 74 | 73 | 72 | Reference |
| B-576 | 77 | 73 | 75 | +1.56 pp |
| B Stage 1 | 79 | 75 | 73 | +3.65 pp |

A ended 1.56 points below its selected start pooled at 6/12, but failed the
original-reference gate on pooled low CPS and individually at 12 CPS. The fresh
bank also exposed greater weakness for A-576 than the admission bank had. B
passed the original-reference gate and improved 2.08 points at low CPS over
its selected start. It lost two wins at 30 CPS relative to B-576.

### Wide-platform generalization and knockback

| Policy | Platform wins / 96 | Own void exits / 96 | No recent impulse / 96 | Recovered on 36 calibrated pushes | Mean outward reduction on those pushes |
|---|---:|---:|---:|---:|---:|
| A-q2 | 81 | 4 | 0 | 28 | 2.332 blocks |
| A-576 | 70 | 19 | 3 | 28 | 2.306 blocks |
| A Stage 1 | 77 | 8 | 1 | 31 | 2.315 blocks |
| B-final | 83 | 4 | 1 | 33 | 2.406 blocks |
| B-576 | 77 | 13 | 4 | 30 | 2.220 blocks |
| B Stage 1 | 75 | 15 | 4 | 32 | 2.447 blocks |

There were 72 impulse controls per policy. Idle fell in 64 and the inward
reference fell in 28. In the 36 calibrated recoverable cases, the endpoints
each exceeded the 60% target. Across all 72 cases, A's voids fell from 31 to
29 and B's fell from 30 to 28 versus their selected starts. A improved recovery
with almost no change in peak outward reduction on the calibrated cases. B
improved its mean reduction by 0.227 blocks, but full combat void losses rose
from 13 to 15. The passive-recovery gains do not fully transfer to contested
edges.

A improved most on 12×17, from 21/32 to 29/32 wins. It fell from 25/32 to
23/32 on 16×16 and improved from 24/32 to 25/32 on 19×13. B scored 25/32 on
each shape at the endpoint. Its largest regression was on 12×17, from 29/32
to 25/32. Both original policies still score higher overall on the unseen
platform bank. These controls test generalization across wide rectangles and
approach directions. They have no narrow bridges or mutable geometry.

### Combos and action efficiency

Values compare the selected start with the Stage 1 endpoint. Damage per tap
includes all applied taps after the policy's click budget, including misses.

| Policy and course | Accepted hits per tap | Damage HP per tap | Combo starts per duel | Combo interruptions per duel |
|---|---:|---:|---:|---:|
| A flat, 12 CPS | .098 → .099 | .202 → .211 | 1.32 → 1.26 | .43 → .58 |
| B flat, 12 CPS | .101 → .104 | .203 → .208 | 1.55 → 1.45 | .39 → .40 |
| A platform, 12 CPS | .070 → .081 | .175 → .186 | .80 → .92 | .27 → .36 |
| B platform, 12 CPS | .082 → .077 | .189 → .186 | .94 → .75 | .36 → .28 |

At flat 6 CPS, damage per tap rose .395 → .402 for A and .394 → .432 for B.
Both stayed below their original references (.465 and .474). At flat 30 CPS
it moved .100 → .098 for A and .088 → .094 for B. On platforms, A cut its
share of taps beyond 3.6 blocks from 58.4% to 55.0%, and B from 60.0% to 58.6%.
B's lower far-tap share did not improve its overall platform hit efficiency.

## Recommendation for the larger run

Keep A-q2 and B-final frozen and retain all Stage 0 and Stage 1 bundles.
Keep the pilot endpoints as candidates. **Hold narrow bridges and the major
overnight run for now.** The wide-platform recovery and no-recent-impulse
targets passed on this sample. A failed original low-CPS retention, and
neither endpoint beat its original on platform combat. Under a larger
fixed bank, compare the Stage 1 midpoint with the endpoint and the original
per lineage. The midpoint is worth checking for B given its working flat
peak. Test pressure recovery as well as passive knockback, especially late
second hits near an edge.

Once both lineages retain flat strength and show contested-edge improvement,
use the same 90/10 mix for the first overnight block. Keep independent
lineages, archived opponents, specialists, flat rehearsal, randomized CPS
and latency, and the two integrity rules. Start with an early 12–30M
checkpoint review, then evaluate every 30–60 minutes against fixed low-CPS
and pressure-recovery banks. Stop on sustained retention failure or a rise
in no-recent-impulse void exits. Keep 8 hours as a wall cap and a nonbinding
decision ceiling. At this pilot's measured wall rate that is roughly
538M decisions per lineage, before any change in evaluation cadence.
Reassess bridges only after a later independent platform gate.

The clean endpoint is `out/next-combat-stage1/archive/round-00245.pt`.
The new independent `out/stage1-final-review` contains 2,304 duel rows and
576 impulse rows, including both controls. All 302 repository regression
tests passed. No promotion holdout was used and no overnight run was launched.
