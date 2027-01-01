# Terrain overnight results and contested-edge follow-up

The run at `out/terrain-overnight-20270101-024123` stopped cleanly for
stagnation at update 9,683, after 475,938,816 decisions per lineage and
4.789 hours. Aggregate wall throughput was 55,212 learner decisions/s.
Median active throughput was 55,892 decisions/s. There were seven complete
working evaluations. Both lineages stayed on Stage 1.

## Complete working curves

Flat entries are sampled wins out of 96 at 6, 12 and 30 CPS. The platform
entry is wins out of 96. A and B each drew once on the first and second
platform evaluations respectively. The other platform outcomes were losses.
The recovery columns use 72 calibrated single and 56 calibrated repeat
cases. The two policies saw the same working scenarios on each review.

| Update | Added decisions/lineage | A flat 6/12/30 | A platform | A single/repeat | B flat 6/12/30 | B platform | B single/repeat |
|---:|---:|---|---:|---|---|---:|---|
| 480 | 23.6M | 75 / 73 / 71 | 70 | 38 / 35 | 74 / 73 / 71 | 80 | 46 / 14 |
| 2,014 | 99.0M | 78 / 69 / 72 | 75 | 41 / 35 | 76 / 74 / 67 | 79 | 44 / 15 |
| 3,523 | 173.2M | 70 / 73 / 67 | 80 | 42 / 27 | 67 / 72 / 72 | 84 | 41 / 21 |
| 5,062 | 248.8M | 74 / 72 / 69 | 76 | 40 / 31 | 73 / 73 / 69 | 82 | 42 / 23 |
| 6,620 | 325.4M | 79 / 72 / 70 | 82 | 38 / 34 | 71 / 74 / 71 | 82 | 41 / 19 |
| 8,165 | 401.3M | 75 / 73 / 67 | 79 | 41 / 26 | 73 / 69 / 73 | 78 | 44 / 18 |
| 9,683 | 475.9M | 74 / 71 / 71 | 81 | 41 / 32 | 74 / 73 / 69 | 78 | 47 / 16 |

A met the 34/56 repeat criterion three times and never met 44/72 single
recovery in this working bank. B met the single gate four times but peaked
at 23/56 on the repeat gate. Both passed retention at all seven checks.
A missed the platform gate at the first check only, and B passed every
platform check. Flat rehearsal increased from 10% to 15% to 20% at the
first two failed reviews. From the second review onward the number of
passing checks or aggregate gate quality never improved enough to reset
the counter. Five further reviews triggered stagnation. Running the same
old gate separately would still have advanced neither lineage.

## Fresh checkpoint comparison

Eight checkpoints played 4,608 new duels, with 96 per layout or flat CPS
cell. The same seats, scenarios, scripted/historical opponents, equipment
and asymmetric links were used across checkpoints. Centered platforms,
contested edge starts, and unseen 4–6-block wide bridges used 12 CPS.
Contested edge starts place the learner 0.7–2.15 blocks in from a boundary
with an opponent approaching from the interior. The learners keep all
ordinary combat actions. A separate 2,880-row diagnostic uses calibrated
single and two-impulse probes, including idle and inward references.

Numbers in the four combat columns are outright wins out of 96. One A-final
flat 12-CPS bout timed out. B-start drew once at the edge and twice on the
wide bridge. B-3523 and B-5062 each drew once at the edge. B-final drew once
on the wide bridge. The remaining outcomes were losses.

| Policy | Flat 6 / 12 / 30 | Platform | Contested edge wins / own voids | Wide bridge wins / own voids | Single /72 | Repeat /56 |
|---|---|---:|---|---|---:|---:|
| A run start | 72 / 69 / 64 | 73 | 50 / 42 | 66 / 24 | 40 | 22 |
| A 2,014 | 69 / 67 / 71 | 76 | 60 / 28 | 76 / 13 | 42 | 30 |
| A 6,620 | 74 / 71 / 70 | 78 | 62 / 25 | 75 / 16 | 40 | 29 |
| **A final 9,683** | **74 / 71 / 72** | **82** | **66 / 22** | **85 / 5** | 44 | 26 |
| B run start | 72 / 73 / 71 | 79 | 65 / 27 | 82 / 9 | 46 | 17 |
| B 3,523 | 70 / 71 / 69 | **83** | 61 / 24 | **86 / 6** | 45 | 21 |
| **B 5,062** | **69 / 68 / 70** | **80** | **62 / 22** | **85 / 4** | 44 | **26** |
| B final 9,683 | 69 / 69 / 73 | 82 | 65 / 21 | 77 / 13 | **49** | 15 |

Select **A final** for overall combat and **A 2,014** as an intermediate
recovery specialist. A 6,620 is the stronger flat intermediate and remains
archived. Select **B 5,062** for terrain continuation. B 3,523 leads on raw
centered-platform and bridge wins by small margins, but B 5,062 has lower
bridge voids, more contested combo interruptions and better repeat recovery.
Keep **B final** as an independent candidate for flat 30-CPS and contested
melee. It improved on B 5,062 in contested wins and lost eight wide-bridge
wins and 11 repeat recoveries. All comparisons use the development bank.

### Behavior

Metrics below pool flat caps for flat values and use 12 CPS for contested
edge. Far taps are applied taps with observed gap above 3.6 blocks. Combo
starts require two consecutive accepted hits within 20 ticks. Pursuit
closure measures frames with a shrinking gap while an opponent is moving
away beyond four blocks. These are measured behaviors, with no attribution
to a deliberate technique.

| Metric | A start → final | B start → 5,062 | B start → final |
|---|---:|---:|---:|
| Flat damage HP per tap | .173 → .191 | .204 → .192 | .204 → .187 |
| Flat accepted hits per tap | .077 → .087 | .096 → .090 | .096 → .088 |
| Flat far tap share | 58.4% → 52.4% | 54.3% → 52.2% | 54.3% → 53.2% |
| Flat combo starts / 288 bouts | 359 → 406 | 426 → 416 | 426 → 421 |
| Edge combo starts / 96 bouts | 85 → 101 | 107 → 111 | 107 → 111 |
| Edge combo interruptions / 96 bouts | 32 → 35 | 29 → 48 | 29 → 42 |
| Flat closure on retreat frames | 16.9% → 19.2% | 19.4% → 19.4% | 19.4% → 18.7% |
| Edge closure on retreat frames | 22.5% → 25.1% | 24.7% → 22.5% | 24.7% → 22.4% |
| Edge mean peak outward travel within 10 ticks of outward S12 | 1.231 → .896 | .998 → .938 | .998 → 1.036 |

A improved pursuit closure without increasing its rate of sprint takeoffs
during retreats (flat 5.83 to 5.30 per 100 flee frames). B 5,062 improved
defensive outcomes and interrupts but gave up some damage per click and
did not materially improve flat pursuit. The displacement statistic
can include active movement, collision and subsequent hits. It is
unadjusted for initial impulse strength or early bout termination.
In the matched isolated repeat probes, outward travel reduction relative
to idle increased from 2.844 to 3.231 blocks for A final and 2.457 to
2.772 for B 5,062. B final fell to 2.290 blocks.

### Why repeat recovery stalled

- **Training exposure.** The 10% wide-platform assignment applied to
  non-rehearsal only, equivalent to 9%, then 8.5%, then 8% of reset draws.
  A decision-weighted estimate from the logged rehearsal schedule is 8.13%
  of reset draws. The logs do not report realized assignments, time at edges
  or repeated edge impulses. The single training platform started near its
  center, so edge pressure required a fight to migrate there naturally.
  Assignment and starting-position changes are the first comparison.
- **Observations.** The residual sees one world-aligned 5×5×5 patch around
  current client feet and subcell coordinates. It can tell known air from
  unloaded space and see nearby support, but terrain outside the two-cell
  horizon aliases to the same patch. It has no terrain history or explicit
  connection between the map and current velocity. Setting only the terrain
  residual output to zero dropped A’s edge wins 66→52 and raised its voids
  22→38. B 5,062 moved 62→51 and 22→42. A and B bridge wins dropped
  85→55 and 85→72. Repeat recovery dropped only 26→22 and 26→23. The channel
  clearly contributes to navigation and survival. These tests do not
  establish whether a larger view, temporal memory, or more exposure is
  necessary for repeat recovery. Keep the schema fixed for the first
  comparison.
- **Diagnostic versus fights.** The second diagnostic S12 is unconditional,
  repeats the initial vector, and is queued at 500 ms. It ignores actual
  attack admission, damage immunity, angle changes, blocking and the
  learner's ability to interrupt the attack. In contested duels with
  at least two outward melee S12s 1–20 server ticks apart, the learner
  avoided void elimination in 15/48→27/49 for A and 27/50→34/55 for B
  5,062 (B final 34/53). These are conditional counts. Avoiding a void
  can include losing on health, and the opponent may never provide this
  exposure in a different policy run. The diagnostic missed the scale of
  the improvement in ordinary combat and should remain a secondary control.
- **Coupled gate.** Simultaneous lineage gating made progress harder in
  principle. Here even asynchronous promotion under the old four-part
  thresholds would have promoted neither. The next test uses a
  per-lineage contested-melee criterion and introduces a small amount of
  wide bridge experience from the start, while retaining flat rehearsal.

Raw rows are in `out/terrain-overnight-independent-v2` and
`out/terrain-overnight-voxel-ablation`. The aborted initial independent
evaluation remains in its own directory. The verified review contains
all intended cases. The promotion holdout stayed sealed.

## Prepared matched follow-up

Begin both lineages from A 9,683 and B 5,062 with full optimizer and critic
state. Use the existing terminal reward, integrity rules, equipment,
latency, CPS, policies and 10% dedicated flat rehearsal. Match 12,042,240
decisions per lineage per arm with a 30-minute safety cap. The default
seed is matched; an optional fourth positional argument specifies a second
matched seed. At this run's wall throughput, the training portion is roughly
7–8 minutes per arm. Allow 30–45 minutes sequentially for all three with
evaluation and checkpointing.

| Arm | Non-rehearsal bouts |
|---|---|
| Control | 90% bounded, 10% centered platform |
| Centered | 70% bounded, 25% centered platform, 5% wide bridges |
| Contested | 70% bounded, 10% centered platform, 15% contested edge, 5% wide bridges |

Center versus contested isolates initial placement at the same terrain
exposure and bridge share. Control versus centered tests the bundle of
additional platform and bridge exposure. The instrumented comparison records
ordinary melee impulse frequency, displacement, void outcomes, combos,
pursuit and action efficiency. Training logs count completed bouts by course,
which can differ from reset shares when duel lengths differ. Evaluate each arm at its matched endpoint
and a predeclared halfway cut against the initializer on a later fixed
development bank with 192 bouts per cell and both seats. Use
`learning.terrain_edge_comparison --cut A-start 0 --cut A-mid 128 --cut A-end 245 --cut B-start 0 --cut B-mid 128 --cut B-end 245 --seed 215402000 --pairs 24`
after the two positional run/output paths.

Progress **each lineage independently**. Before adding ledges to a
lineage, require the current flat retention tolerances, at least 55%
competitive score on contested edges, at most 25% own voids there, at
least 65% avoidance of void elimination after repeated outward melee
impulses in at least 60 eligible bouts, and at most 10% own voids on
wide bridges. Repeat on a second development seed bank before promoting
layout difficulty. An unsuccessful lineage keeps its current mix. The
runner accepts `--terrain-stage 1 --terrain-stage-b 2` (or the reverse)
for independent fixed assignments using the selected saved cuts. Phase 2
in the edge mix keeps wide bridges and introduces ledges. Narrow bridges
remain a separate later decision. The synthetic impulse probe continues
as a diagnostic, independent of the layout decision.

Preview only:

```sh
for arm in control centered contested; do
  bash scripts/terrain-edge-pilot.sh preview "$arm" "out/terrain-edge-$arm-p1"
done
```

No pilot or major run was launched.

## Managed localhost testing

Close both clients and stop any previous server. From this worktree run:

```sh
PY=../SwordBot/out/rl-venv/bin/python
MODELS=out/terrain-overnight-independent-v2
"$PY" -B -m diagnostics.fixed_duel --server-only --isolated-world \
  --terrain-models "$MODELS/A-recovery.pt" "$MODELS/A-final.pt" \
                 "$MODELS/B-best.pt" "$MODELS/B-final.pt" \
  --rounds iB4NANA_ SplitSplat72
```

This starts a disposable localhost world without opening clients. Join
`127.0.0.1:25565`, or use the existing proxy ports for injected delays.
For flat control, start a round immediately. For terrain, print commands
below and paste them into the disposable server console after joining.
Apply only one layout to a fresh isolated world per session.

```sh
python3 -B -m diagnostics.terrain_lab commands --layout managed-platform
python3 -B -m diagnostics.terrain_lab commands --layout managed-wide-bridge
```

Use 8-block rounds on the platform and 12-block rounds on the bridge so the
two spawns are in opposite rooms. Both existing CPS and latency controls
remain available.

```text
/round kit human diamond-wood
/round kit bot diamond-wood
/round cps 12
/round start 8 terrain-a-final-sampled 0
/round start 12 terrain-b-mid-greedy 0
```

Select any of `terrain-a-mid`, `terrain-a-final`, `terrain-b-mid`, and
`terrain-b-final` with the `-greedy` or `-sampled` suffix. The Java
controller reads loaded client full blocks and uses the complete learned
terrain residual. Recorded policy rows include the terrain inputs. All four
bundles matched Python features and actions at the eight tested CPS limits.
The built bot and diagnostic agent passed the vanilla headless round test.
Live GUI deployment and terrain gameplay remain unverified. Partial block
shapes and unloaded sections differ from the simulator's fully loaded
full-block maps.

Validation used 303 repository regression tests, six targeted gate and
assignment tests, and the small mixed-cut native preflight with 62
administrative truncations. The actual four selected exports agreed
with Python on 9,909 decisions across the eight CPS settings. Maximum
logit error was `2.03e-5`.
