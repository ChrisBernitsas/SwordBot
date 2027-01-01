# Stage 0 combat pilot

## Validation gate

The [live bridge follow-up](TERRAIN-EDGE-RESULTS.md#follow-up-live-capture) validated
three standing punches, both bridge seams and a stationary jump landing against the
Python authority and native replay. It reproduced the edge knockback through the
void plane. The 43-tick live delay from that crossing to death is the known difference
from the arena cutoff. Sneak knockback and damaging landings retain the existing
automated coverage. All 13 terrain regression tests passed.

## Run and evaluation design

`out/next-combat-stage0` starts A at A-q2 (resident cut 8320) and B at B-final
(cut 16704). The saved starts match the source actors exactly and each actor and
critic optimizer retains its six state entries. Stage 0 uses vanilla melee coefficients,
unbreakable swords, corrected blocking synchronization, bounded flat courts and a
90-second administrative cut. Native rollout uses 1,536 arenas, 32 steps per regular
fragment, six workers and four learner threads. The launcher keeps the configured
55/20/5/10/10 self-play/archive/specialist/script/rehearsal mix, independent latency,
enchanted Bedwars and P4 kits, and 50% of assignments at 30 CPS.

The working panel uses fixed mirrored scenarios with four bouts per matchup, cap
and mode. Its flat panel includes 6/12/30 CPS and its bounded panel includes 12/30.
One opponent is the changing peer. The separate development bank uses both seats
on six fresh held-out scenarios per cell, 12 and 30 CPS, both inference modes, and
four fixed opponents (A223, B223, P4 and HumanReentryLive). It compares the complete
Stage 0 endpoints with their own frozen starting weights, under the same configured
combat rules. Both learned roles receive the cell's CPS limit in direct matchups.
The policy sees the normal observer output throughout. Fresh scenario seed
`205247400` is independent of the working panel and the sealed promotion holdout.

The pursuit control uses a separate bank with five non-reentering movement
styles, both seats and 75 ms RTT. It measures a valid client pick, accepted damage
and whether the authoritative geometry entered reach, which can differ at latency.
The direct controller gives a calibration point. Combo counts are runs of at least
two accepted hits without a return hit and with at most 20 ticks between hits.
They describe observed sequences and do not establish intent. Action efficiency
denominators are applied attack taps after masking. Far actions use observed
distance. The fixed duel panel ends at 600 ticks and is kept separate from the
longer bounded working bouts.

## Learning curves and retention

These are fixed-opponent working-panel scores with the changing peer removed.
The flat panel has 240 bouts per lineage per checkpoint. The bounded panel has
160. A timeout gets half credit and remains separate from outright wins.

| Update | Added decisions per lineage | A flat score (W/L/T) | B flat score (W/L/T) | A bounded score (W/L) | B bounded score (W/L) |
|---:|---:|---|---|---|---|
| 0 | 0 | 73.3% (175/63/2) | 77.9% (185/51/4) | 73.1% (117/43) | 71.9% (115/45) |
| 192 | 9,437,184 | 73.5% (174/61/5) | 70.2% (164/67/9) | 75.6% (121/39) | 73.8% (118/42) |
| 384 | 18,874,368 | 71.9% (170/65/5) | 74.4% (173/56/11) | 72.5% (116/44) | 71.9% (115/45) |
| 576 | 28,311,552 | 73.5% (175/62/3) | 72.7% (171/62/7) | 75.6% (121/39) | 75.0% (120/40) |
| 611 | 30,001,152 | 69.6% (165/71/4) | 72.9% (169/59/12) | 76.9% (123/37) | 75.6% (121/39) |

There were no draws or administrative cuts in those working-panel cells.
On the full working flat panel with both fixed and peer matchups, sampled
30-CPS scores moved from 72.7% to 65.9% for A and 76.1% to 71.6% for B.
Sampled 6-CPS scores moved from 68.2% to 67.0% for A and 76.1% to 70.5%
for B. The endpoint gains on bounded courts did not extend to this flat panel.

In the fresh evaluation, each cell aggregates 48 bouts across four opponents.
Each entry shows initial → endpoint outright wins. There were no draws or
timeouts in the 768 duels, so losses equal 48 minus wins.

| Policy | Sampled 12 CPS | Sampled 30 CPS | Greedy 12 CPS | Greedy 30 CPS |
|---|---:|---:|---:|---:|
| A | 36 → 37 | 35 → 35 | 38 → 38 | 39 → 40 |
| B | 39 → 34 | 34 → 38 | 36 → 39 | 35 → 37 |

Pooling caps, A went 71 → 72 sampled wins and 77 → 78 greedy wins out of
96. B went 73 → 72 sampled and 71 → 76 greedy. Against archived A223 and
B223 alone, the pooled sampled totals stayed 29 → 30 for A and 30 → 29
for B out of 48. B's sampled 30-CPS gains did not transfer to 12 CPS.
Against P4, A went 18 → 20 sampled and 20 → 22 greedy wins out of 24.
B tied its sampled P4 result at 20/24 and reached 22/24 greedy from 20/24.
HumanReentryLive remained a strong matchup for all four checkpoints, with A
sampled 24 → 22 and B sampled 23 → 23 out of 24. This specialist control
does not establish a counter to a human re-entry. The pilot shows bounded-court
gains and a promising B greedy result. The working and fresh panels together
do not establish general flat-ground improvement or consistent sampled retention.

## Action efficiency, combos and pursuit

| Sampled policy and cap | Accepted hits per tap | Damage HP per tap | Combo starts per duel | Opponent combos interrupted per duel |
|---|---:|---:|---:|---:|
| A at 12 CPS | .117 → .101 | .228 → .206 | 1.42 → 1.31 | .40 → .40 |
| A at 30 CPS | .052 → .046 | .101 → .092 | 1.58 → 1.38 | .60 → .44 |
| B at 12 CPS | .125 → .106 | .236 → .196 | 1.71 → 1.81 | .73 → .44 |
| B at 30 CPS | .054 → .044 | .102 → .084 | 1.52 → 1.65 | .31 → .52 |

All four sampled cells lost damage efficiency. In the 30-CPS duels the share
of taps outside 3.6 blocks rose from 57% to 61% for A and 56% to 61% for B.
Far use and sneak became more common in both sampled policies. A's greedy
upward aim at distances of at least 6 blocks rose from 6.5% to 36.8% at
30 CPS. B's greedy rate fell from 5.8% to 2.1% in the same condition. B's
combo starts increased, but combo interruption changed direction with cap. A had
fewer combo starts, with no consistent improvement in interrupting return hits.

On the independent pursuit bank each policy achieved a legal client pick and
landed damage in all 60 bouts per mode. The median time to first sampled damage
was 1.20 → 1.20 s for A and 1.225 → 1.20 s for B. Sampled runs reaching
authoritative hitbox distance increased from 16 → 28 for A and 12 → 20 for B
out of 60. No policy reached that distance against the full-speed sprint
control. The direct controller scored a pick and damage in 50/60 and reached
server geometry in 6/60. Sprint takeoffs per bout changed little, so the
pursuit bank supports a modest sampled spacing gain. In actual duels the
share of fleeing ticks with meaningful gap closure fell in all four sampled
cells. There is no consistent evidence of improved sprint-jump pursuit under
combat pressure.

## Budget and throughput

The job finished on its exact budget at update 611 in **24m 42s**. Each
lineage collected **30,001,152** additional decisions in 610 full fragments
and one 18,432-decision fragment. Combined native collection plus PPO averaged
**50,868 learner decisions/s** and **51,430 server ticks/s** over 19m 40s of
update time. Including checkpointing and working evaluations, wall-clock
throughput was **40,484 learner decisions/s**. The maximum logged rollout
versus learner likelihood difference was `5.72e-6`. A ended at 666,072,243
cumulative server ticks and B at 1,082,222,293.

The complete two-lineage endpoint is
`out/next-combat-stage0/archive/round-00611.pt`. Periodic bundles, references,
logs, the fresh evaluation bank, and derived actors remain local. The new
review can be reproduced in a fresh output directory:

```sh
PY=../SwordBot/out/rl-venv/bin/python
"$PY" -B -m learning.combat_stage0_review out/next-combat-stage0 \
  out/next-combat-stage0-review-repeat --pairs 6 --workers 4
```

## Recommended next milestone

Keep A-q2 and B-final as references and keep the endpoints as candidates.
Before selecting a training initializer, compare the endpoints and update 576
on a larger fixed low-CPS retention bank and a Stage 1 edge recovery panel. If
retention holds, use a bounded Stage 1 pilot with 90% bounded flat and 10% wide
platforms among non-rehearsal bouts. Retain the dedicated flat rehearsal share.
Use symmetric edge distances, mirrored lateral pushes and fresh asymmetric
latencies. Track unforced void exits, recoveries under incoming knockback, and
re-engagement after a retreat alongside flat 6/12/30-CPS combat. Continue to
treat damage near the void cutoff as a separate live timing discrepancy.
Gate narrow bridges and irregular terrain on improvements in those tests.
Keep actions independent and monitor far clicks and upward aim before changing
the objective. The current evidence supports a staged platform pilot after
review, with no case for endpoint promotion or a full overnight run yet.
