# Matched terrain CPS pilot

## Design

Both arms start from the full two-lineage contested-edge iteration-245
bundle in `out/terrain-edge-contested-p1`. Each arm has 245 PPO
updates and a target of 12,042,240 new learner decisions per lineage.
Both keep the same optimizer settings, arena and opponent sampling rules,
equipment distribution, variable latency, unbreakable equipment and
corrected sword-block synchronization. Self-play peers and archived
snapshots evolve separately in each arm. The two learners in an arm are
coupled through training opponents, and this comparison uses one matched
pair of arena streams.

| Assigned CPS | Legacy weight | Lower-CPS weight |
| --- | ---: | ---: |
| 1–3 | 0% | 5% |
| 4–7 | 10% | 20% |
| 8–11 | 10% | 25% |
| 12–19 | 13.33% | 30% |
| 20–29 | 16.67% | 15% |
| 30 | 50% | 5% |

Caps are uniform over integers within each band and independently sampled
for the two players at reset using separate seeded streams. Mean assigned
cap is 22.65 CPS in legacy and 13.40 in the lower-CPS arm. Both enforce
the same rolling one-second budget, three presses per client tick and
client-visible remaining budget. Right-click controls are unchanged.
Rehearsal is 10% of assignments. Among other bouts both lineages use
70% bounded flat courts, 10% centered platforms, 15% contested-edge
starts, and 5% wide bridges.

Both arms reached the exact decision budget. Source and iteration-zero
actor and critic tensors, both optimizer states, schema, saved random
state and counters matched exactly.

| Arm | Time | Combined learner decisions/s | Median active decisions/s |
| --- | ---: | ---: | ---: |
| Legacy | 10:14 | 39,233 | 43,249 |
| Lower CPS | 10:05 | 39,797 | 42,993 |

The small in-run fixed-opponent check had 48 sampled bouts per
lineage. A scored 32/48 at initialization and at both endpoints.
B scored 35/48 at initialization, 34/48 on legacy and 32/48 on lower CPS.
The fresh panel below is the comparative evidence.

## Evaluation

The fresh sampled panel crosses A223, B223, PracticeHacker P4 and
HumanReentryLive on mirrored seats, with 24 seed clusters and 192 bouts
per checkpoint and cap cell. Both endpoints and starting policies run
all eight established symmetric cap cells and both directions of 1/30,
4/30, 6/20 and 12/30 on flat ground. Platform, contested-edge and
wide-bridge cells are symmetric at 6, 12 and 30 CPS. Midpoints run flat
6, 12 and 30 and contested-edge 12. Fixed caps also apply to the scripts.
The crossed kits include 25% of the panel for each direction of
Protection IV diamond versus iron-wood and 25% Protection IV diamond on
both sides. Each role keeps its kit and latency range in both seats.

Score credits wins as one and draws or timeouts as one half. The saved
cells report all four outcomes separately. Damage per tap counts applied
damage, including additional damage inside the hurt-resistance window.
Combo starts require two unanswered accepted hits within 20 server ticks.
An interruption is an accepted return hit within 20 ticks after an
opponent has landed at least two unanswered hits. Pursuit closure is the
fraction of fleeing frames where the gap shrinks by more than 0.02 block.
Far taps use a 3.6-block horizontal threshold. Far use, sneak, upward
aim and grounded jump use six blocks. These are observable action and
outcome measures. They do not establish tactical intent.

Repeated melee knockback means two outward, applied velocity updates
within 20 server ticks on a contested edge. The survival rate conditions
on that exposure. Peak outward displacement is measured over the next
ten ticks and includes movement and later impulses. Both are descriptive
combat measures with policy-dependent exposure.

Run the fresh development panel locally from completed training runs.

```bash
bash scripts/terrain-cps-review.sh \
  out/terrain-cps-legacy-p1 out/terrain-cps-wide-p1 out/terrain-cps-p1-review
```

The review stores the fixed-panel seed and checkpoint hashes, per-bout
results, symmetric and asymmetric score/behavior tables, equipment and
latency breakdowns, paired score differences, and working evaluation
curves. The promotion holdout stays sealed.

## Results

The development bank ran 31,872 bouts in about 9m 22s. Symmetric low
means 4, 6, 8 and 10 CPS. Symmetric mid means 12, 15 and 20 CPS.
Asymmetric rows pool the four pairs in each direction. All numbers
below are percent scores.

| Flat condition | A start | A legacy | A lower CPS | B start | B legacy | B lower CPS |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Symmetric low | 62.8 | 63.9 | 63.0 | 61.9 | 62.4 | 62.4 |
| Symmetric mid | 62.1 | 62.3 | 62.4 | 61.1 | 62.2 | 62.4 |
| Symmetric 30 | 59.9 | 62.5 | 62.5 | 61.7 | 63.3 | 61.5 |
| Lower cap than opponent | 55.0 | 54.0 | 53.4 | 54.6 | 54.4 | 55.1 |
| Higher cap than opponent | 66.2 | 67.6 | 66.3 | 66.3 | 67.1 | 66.1 |
| All flat cells | 61.4 | 62.0 | 61.3 | 61.0 | 61.6 | 61.5 |

| Fixed course and cap | A start | A legacy mid | A legacy end | A lower mid | A lower end | B start | B legacy mid | B legacy end | B lower mid | B lower end |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Flat 6 | 62.0 | 64.1 | 64.8 | 64.1 | 60.7 | 62.2 | 61.2 | 62.0 | 64.8 | 61.5 |
| Flat 12 | 63.3 | 63.3 | 60.9 | 63.3 | 62.5 | 62.0 | 62.0 | 61.2 | 60.9 | 63.3 |
| Flat 30 | 59.9 | 61.5 | 62.5 | 63.0 | 62.5 | 61.7 | 61.2 | 63.3 | 61.5 | 61.5 |
| Contested edge 12 | 72.4 | 77.1 | 76.8 | 74.0 | 77.1 | 66.9 | 65.9 | 75.0 | 71.6 | 73.2 |

At flat 30 CPS A had identical outcomes under both training
distributions, 119 wins, 71 losses and 2 timeouts. B had 121/70/1
on legacy and 117/73/2 on lower CPS. The paired lower-minus-legacy
30-CPS difference was 0.0 points for A (nominal 95% interval
−2.2 to +2.2), and −1.8 for B (−5.8 to +2.1). All symmetric flat
scores stayed within 1.4 points of initialization at low CPS and within
2.6 points at 30. At 1 versus 30, the lower-CPS caps yielded 42.2% for A
and 43.5% for B versus 39.8% and 39.1% for legacy. The pooled asymmetric
disadvantage effects were −0.6 and +0.8 points, with both intervals
crossing zero. The single matched training stream per arm limits
generalization of these estimates.

In equal Protection IV gear, across the flat CPS cells A scored
87.4% on legacy and 87.3% on lower CPS, and B scored 84.8% and 85.4%.
The symmetric 30-CPS Protection IV subset has 48 bouts per checkpoint.
A scored 91.7% and 93.8%, and B scored 92.7% and 87.5%. Iron-wood against
Protection IV stayed below 1% in both arms. These extreme mismatches
mostly measure gear disparity. When the learner had over 20 ms more RTT
than the opponent, A scored 53.5% and 52.7% and B scored 55.0% and 52.8%
on legacy and lower CPS respectively. Against HumanReentryLive on flat,
A scored 67.2% and 66.3%, and B scored 69.7% and 68.8%.

### Combat behavior

At symmetric flat 30 CPS, A's realized rate fell from 24.18 to 20.93
taps per second and damage per tap rose from 0.062 to 0.075. B moved
from 23.31 to 22.40 taps per second and from 0.066 to 0.070 damage per
tap. Accepted hits per tap rose from .053 to .062 for A and from .056
to .060 for B. Admitted attack rejection fell from 79.9% to 76.7% for A
and 78.9% to 78.3% for B. Under symmetric low caps, damage per tap
rose from .240 to .266 for A and stayed near .235 for B. The conceded
damage and wins still matter alongside click efficiency.

Across all flat caps, accepted damage overrides were 4,746 legacy
versus 4,633 lower CPS for A and 5,636 versus 5,303 for B. At 30 CPS
the share of accepted hits that were overrides moved 17.1% to 16.5%
for A and 19.0% to 17.6% for B. Flat 30-CPS combo starts per 100
accepted hits changed 21.2 to 19.3 for A and 22.2 to 22.9 for B.
Combo interruptions per 100 incoming accepted hits changed 11.4 to
12.8 and 11.8 to 11.9. At lower caps the direction of combo changes
varied across learners and matchups.

Flat 30-CPS long-range blocking fell from 1.8% to 0.5% of far
decisions for A and 1.6% to 0.2% for B. Upward aim fell from 11.0%
to 1.6% and 16.6% to 11.2%. Far sneaks and large turns also declined.
Far grounded jump requests increased for A from 18.1% to 33.4%.
B decreased from 30.2% to 28.3%; B also jumped less on most low-CPS
conditions. Flat pursuit closure at 30 CPS changed 20.7% to 20.9%
for A and 20.3% to 22.4% for B. Jump requests during pursuit increased
for A and decreased for B. Those rates and the re-entry opponent outcomes
give limited evidence for a new coordinated pursuit or re-entry skill.
Near edges, far use increased for B across all three symmetric caps.

### Terrain

Each cell here pools three caps, with 576 bouts per checkpoint and
course. Outcomes are wins/losses/timeouts/draws.

| Lineage and course | Start score | Legacy score and outcomes | Lower CPS score and outcomes | Own voids, start → legacy → lower CPS |
| --- | ---: | --- | --- | --- |
| A platform | 92.9% | 91.6% (527/48/1/0) | 91.8% (528/47/0/1) | 8 → 10 → 11 |
| A edge | 70.8% | 72.8% (419/156/0/1) | 74.1% (427/149/0/0) | 118 → 111 → 95 |
| A wide bridge | 90.0% | 87.8% (504/69/0/3) | 87.2% (500/72/0/4) | 33 → 52 → 50 |
| B platform | 91.7% | 91.5% (527/49/0/0) | 93.8% (540/36/0/0) | 10 → 13 → 3 |
| B edge | 68.5% | 74.2% (426/147/0/3) | 74.4% (428/147/0/1) | 143 → 106 → 107 |
| B wide bridge | 88.8% | 87.7% (505/71/0/0) | 92.1% (529/44/0/3) | 42 → 39 → 26 |

B's strongest specific result was the 12-CPS bridge cell, 95.3% on
lower CPS versus 87.5% on legacy (paired +7.8 points, nominal interval
+1.8 to +13.9). A regressed at bridge 6, 86.7% versus its 92.7%
initializer. Voids without a recent melee impulse across the bridge
panel rose from 1 to 9 for A and fell from 15 to 7 for B.

Survival after repeated outward melee across all contested-edge caps
moved 181/296 → 183/288 → 192/285 for A and
175/311 → 190/291 → 193/295 for B. A's lower-CPS endpoint still
survived only 60/100 such bouts at 30 CPS. B survived 68/100 at 12
CPS and 62/97 at 30 CPS. Peak outward displacement per impulse
was .790 → .814 → .759 blocks for A and .857 → .767 → .753
for B. Average measured incoming outward impulses were comparable
at about .74 blocks/tick. These descriptive results are consistent
with better recovery in some conditions. The trajectories include
both players' decisions and do not isolate deliberate redirection.

## Sustained-run recommendation

Use both lower-CPS iteration-245 endpoints as candidates. Keep the
original iteration-245 contested bundle and the legacy endpoints
frozen as stage-specific retention references. A offers the clearest
flat efficiency gain with matched 30-CPS outcomes. B offers the
clearest terrain gain with a modest 30-CPS point-estimate cost.
Broad competitive improvement is unproven.

Retain the tested lower-CPS distribution and independently sampled
player caps for the first 30M decisions per lineage of the next stage.
Keep the existing 10% flat rehearsal, resident PPO settings, league
mix, asymmetric latency, kits and blocking rules. For A, retain the
contested Stage 1 mix and prioritize recovering bridge 6-CPS performance.
For B, use contested Stage 2, taking five points of non-rehearsal
assignments from bounded courts for ledges. That gives 65% bounded
courts, 10% centered platforms, 15% contested edges, 5% wide bridges
and 5% ledges among B's non-rehearsal bouts. B's prior independent
gate and its current 12-CPS edge/bridge results support this limited
exposure. Keep narrow bridges out of both lineages for now.

At 30M, check sampled 6/12/30 flat retention, mirrored lower/higher-cap
matchups, equal Protection IV and RTT disadvantage, wide-bridge voids,
and actual repeated outward melee survival. Compare A against both its
initializer and new candidate, and compare B against both its candidate
and legacy 30-CPS endpoint. Keep the previous stage if retention falls
below the existing tolerances or repeated melee survival stays below
65% in the targeted recovery bank. If high-CPS retention falls, increase
30-CPS exposure as a separately measured adjustment. Recheck at 60M,
90M and 120M, while keeping the strongest independent A and B cuts and
periodic resumable checkpoints. At the pilot's combined wall throughput,
120M decisions per lineage would take roughly 1h 41m before extended
evaluation and any ledge overhead. No sustained run was launched.

## Local artifacts and checks

The exact source bundle is `out/terrain-edge-contested-p1/archive/round-00245.pt`.
The two resumable endpoints are in `out/terrain-cps-legacy-p1/archive`
and `out/terrain-cps-wide-p1/archive`, each named `round-00245.pt`.
The review lives in `out/terrain-cps-p1-review`, with actor exports,
per-cell W/L/timeouts/draws, equipment and latency splits, and paired
contrasts in CSV. `out/terrain-cps-p1-logs` retains launches, source
checks and regression output. All previous checkpoints and recordings
were preserved. The evaluation ran offline.

The full regression suite passed 305 Python tests and its Java checks.
Six additional terrain gate tests and a capped 1/30 CPS mirrored
Protection IV smoke on all four courses passed. The complete capped
panel verifies matched row counts and paired scenario coverage.
