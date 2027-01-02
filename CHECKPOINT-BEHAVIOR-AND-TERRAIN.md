# Low245 and Cont611 behavior and next terrain experiment

## Matched long starts

The new decision and handler panel contains 960 complete offline fights.
Each candidate faced A-q2 and B-final at longitudinal separations of
6, 10, 15 and 20 blocks, with six seeds in both seats, 30 CPS per player,
and separate greedy and sampled modes. References played each other.
Starts used a wide uninterrupted floor, mixed equipment, independently
drawn directional delays, varied facing, vanilla knockback, unbreakable
equipment and synchronized blocking. The same seed, seat and rival were
reused for every contemporary candidate. Both sides were active and
could close the gap. This tests opening engagement, not unilateral
pursuit against a runner. The promotion holdout stayed sealed.

| Start | Range of model/mode median time to observed separation ≤3.4 |
|---:|---:|
| 6 blocks | 0.41–0.45 s |
| 10 blocks | 0.76–0.81 s |
| 15 blocks | 1.15–1.16 s |
| 20 blocks | 1.53–1.61 s |

Every bout reached the contact threshold. The newer models approached
more consistently in sampled mode, holding W in 99.7–99.9% of their
opening decisions at six blocks or farther, versus 90.8–92.4% for the
references. The absence of a contact-time gain argues against claiming
better pursuit from this experiment alone. Greedy W was held throughout
these opening samples for all six models.

| Model | Greedy wins / bouts | Sampled wins / bouts | Sampled taps / 100 far decisions | Sampled sneak / block held % | Sampled up-look % | Sampled yaw / pitch p95 step |
|---|---:|---:|---:|---:|---:|---:|
| A-q2 | 24/48 | 29/48 | 132.0 | 2.5 / 6.4 | 17.5 | 18° / 45° |
| B-final | 24/48 | 25/48 | 137.8 | 3.5 / 9.8 | 19.6 | 27° / 34.2° |
| A-low245 | 48/96 | 47/96 | 104.0 | 0 / 0.1 | 6.7 | 10.8° / 3.6° |
| B-low245 | 53/96 | 58/96 | 110.5 | 0 / 0.1 | 8.8 | 10.8° / 3.6° |
| A-cont611 | 45/96 | 50/96 | 107.5 | 0 / 0.7 | 2.7 | 18° / 3.6° |
| B-cont611 | 43/96 | 46/96 | 101.8 | 0 / 0.2 | 6.4 | 18° / 3.6° |

There were zero timeouts or draws. The references' results here are
against each other and have half as many bouts. The four candidate rows
share their reference opponents. B-low245 leads this panel in both
inference modes. The A continuation trades a small sampled win gain
for a small greedy loss. The [previous short-start and terrain panel](COMPMC-TERRAIN-CHECKPOINTS.md)
still favors A-low245 on platforms, B-low245 on bridges, and B-cont611
on raised ledges by a small margin. Keep both continuation checkpoints
for evaluation.

### Timing and control layers

The far columns use opening decisions at separation ≥6 blocks. Up-look
is pitch ≤−15° on this level floor. A rapid reversal is a sign change
between consecutive changes each ≥5° and within 75 ms. Sampled reference
yaw/pitch reversals were 4.9–5.4 / 4.4–4.9 per 100 far decisions;
newer models were 0.5–1.2 / 0.0. At greedy inference p95 pitch
steps fell from 10.8–18° to 0.3–1.2°. Sampled W transitions fell
from roughly 10–11 to under one per 100 far decisions. New-model
sampled strafe holds usually closed after about one client decision
(roughly 50 ms). Contiguous greedy W holds usually ran through the
opening window and are right-censored. Sprint request and actual
sprinting are separate. In sampled far decisions, the references
requested sprint 83–84% and were actually sprinting 75–77% at the
decision boundary. The new models requested sprint 95–99% and were
sprinting 92–93%. New sampled opening jump holds remain common
(about 62–78%), and the extra jumps are not evidence of interception.
By input history, the low245 policies retained long W holds and regular
sprint jumps in this simple closing task.

Whole-bout median requested press spacing was 47–49 ms across the panel.
Same-decision extra presses were 7–18% of intervals for the four newer
sampled policies and 32% for the references. They count as zero elapsed
decision time and still consume CPS budget. They are neither extra
client ticks nor extra accepted damage. The simulated median generated
attack-packet spacing was 49–50 ms; gaps in ranged or disengaged segments
are substantially longer. The simulator used normal targeting and input
dispatch, and emitted only 13 total opening attack intents for the eight
candidate/mode cells before first observed contact, despite thousands of
swing packets. A visible separation threshold is not a ray reach bound.

Current CompMC uses the actor's masked choices as the HUD request. It
updates the camera, refreshes the ordinary pick, clears attack when the
pick is not the designated target, and can suppress use when the held
item or pick fails its sword-use guard. It then updates action history
and the click budget with the filtered choices. A final outbound ID guard
can still veto a later bystander pick. The offline panel did not insert
these CompMC-specific guards. Lower pitch and steadier movement are
observable in the unfiltered simulator policy outputs. A live quiet
sword alone could instead reflect controller suppression.

The latest available matched local reference was the clean 26-round
PolySprint-off A-q2 capture. Re-analysis paired 3,961 decisions with
tick-end keys. For greedy there were 987 requested taps, 924 observed
swing sends and 400 attack sends within the corresponding decision
windows. In sampled mode the counts were 1,032, 977 and 284. Ten
decision windows differed from the sampled end-of-tick held key states.
The recorded movement axes, active item, sprint and focus fields
distinguish a held key from the input movement actually used. Across
the sampled reference segment, median applied yaw and pitch step were
both 0.6° and the median attack packet interval was 50.6 ms. These
figures include combat and disengagements at the recorded caps and
latencies. Late Netty writes can cross tick end, so the paired counts
are diagnostic windows, not per-press delivery accounting. There are
no equivalent permitted localhost recordings for the four newest
models in the reviewed captures. CompMC capture remains disabled.
See the [reference live audit](COMBAT-INTEGRITY-POLYSPRINT-OFF.md).

## Hit selection and sequence measurements

The sampled 30-CPS panel below uses a modeled accepted sprint hit to
start tracking. A processed sprint-on event must survive until the next
accepted sprint hit. Rejections do not consume the follow-up. Reported
candidates are unique input edges in the 250 ms window preceding the
restart and following the first hit. “Block” is a requested use edge.
A W release or S press alone is not a full tap sequence. Multiple edges
and no observed edges are separate outcomes.

| Model | Accepted / requested clicks | HP / requested click | Server reset / eligible | W release | S press | Sneak | Block-use | Sprint key | Multiple | No edge |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A-q2 | 4.5% | .075 | 200/274 | 11 | 0 | 1 | 20 | 33 | 89 | 46 |
| B-final | 4.7% | .079 | 153/250 | 2 | 0 | 0 | 30 | 18 | 40 | 63 |
| A-low245 | 6.3% | .104 | 348/525 | 7 | 0 | 2 | 99 | 15 | 25 | 200 |
| B-low245 | 5.9% | .100 | 329/516 | 5 | 0 | 0 | 102 | 19 | 26 | 177 |
| A-cont611 | 5.8% | .098 | 336/503 | 8 | 0 | 0 | 79 | 40 | 58 | 151 |
| B-cont611 | 5.8% | .098 | 317/492 | 4 | 0 | 1 | 107 | 6 | 9 | 190 |

An additional check required the W release to be followed by a W press,
or the S press by an S release, in the same pre-restart window. The
sampled W/S pair counts among confirmed restart sequences were 66/33
for A-q2, 23/12 for B-final, 17/6 for A-low245, 12/1 for B-low245,
33/6 for A-cont611, and 10/1 for B-cont611. These counts can overlap
other inputs and the two tap types can overlap each other. The current
evidence does not establish any one input as the reset cause.

Low245 improved damage efficiency in this panel without a corresponding
increase in reset conversion over both references. Most conversions
lack a unique mechanism. The old A-q2 localhost server trace confirms
44 reset conversions over 26 rounds. Its server C0B reports carry state,
not the initiating key, and those live rounds used different conditions.
Neither the observed reset counts nor the extra-sprint knockback formula
establish that a particular input transition improves winning.

The four newer sampled policies had 264–292 takeoffs within 150 ms
after a distinct applied velocity event across 96 bouts each. Median
delay was about 18 ms for three and 29 ms for A-cont611. These represent
post-application timing, not prediction of hits or proof of a helpful
jump reset. To establish benefit, replay a matched received-velocity
boundary with and without the jump at that client tick, measuring
displacement and the next accepted exchange at controlled latency.

The four contemporary policies had 141–153 two-or-more accepted-hit
combo starts and 127–136 breaks of opposing combos in sampled play under
the same 20-server-tick window. They delivered 133–161 stronger
overrides and 396–434 critical hits. As an example, B-low245 at 20 blocks
versus A-q2 (seed 217340000, seat 0) landed a 1.80 HP sprint-critical
override at 2.050 s, a fresh 5.40 HP unsprinted critical at 2.100 s,
then took a blocked 2.38 HP critical in the same server tick. Handler
sequence orders those events. The first two resemble a combo in the
aggregate, and the immediate return hit illustrates why this cannot
stand in for sustained spacing or knockback control.

## Terrain and observation proposal

`physics.terrain.elongated_platform` prepares a 12 × 60 course by default,
with configurable height, edge margins for both spawn points, reflected
edges and a rotated orientation. Separation is longitudinal. The default
feet height is 64 and adjudication ends the bout once a movement report
crosses below Y=62. This uses the existing arena cutoff, independent of
ordinary native/Python collision and sneak. It is a tournament rule
rather than Minecraft's world-void timing. The new parity test exercises
the cutoff in both orientations with asymmetric links.

For a disposable localhost world, generate the layout and commands:

```sh
cd "$HOME/Desktop/Bedwars AI/SwordBot-terrain-fall"
PY=../SwordBot/out/rl-venv/bin/python
"$PY" -B -m diagnostics.terrain_lab layout --layout elongated-platform
"$PY" -B -m diagnostics.terrain_lab commands --layout elongated-platform
```

The exported stone surface is from X −449 through −438 and Z −650
through −591 at Y=63. Clear the area and paste the commands into an
isolated flat server after loading the chunks. Start at feet
`(-443,64,-630)` and `(-443,64,-610)` for a centered 20-block pass.
For the same near-edge pass use X −448.45 for both. The command export
builds geometry only. Managed localhost rounds still need an explicit
fall-plane rule if they are to end at Y=62. A vanilla manual fall
continues below that plane. No new live capture was run.

For a new, opt-in observation version:

1. Preserve the current 253-float radius-two XYZ/voxel patch unchanged.
2. Add own-position 8-sector summaries at ranges 3–5, 6–10 and 11–20
   blocks. For each, encode known coverage, supported fraction among
   known cells, nearest confirmed unsupported transition, and clipped
   minimum/maximum support height relative to the feet. Supply
   separate masks where no reliable transition or height is observed.
   Missing chunks and incomplete vertical bands stay unknown. Summaries
   describe support evidence, not path connectivity or guaranteed safety.
3. Reuse those summaries around the last client-visible opponent position
   and tracked observation age. Mask the entire opponent terrain channel
   if its anchor is unavailable. Use only blocks in the observing
   client's loaded world, with no server footing, future motion or
   inferred opponent chunk visibility.
4. Cache occupied columns from immutable simulator geometry and from
   ordinary client block/chunk updates. Reuse them for both anchors at
   each decision. Preserve absolute voxel orientation and use an
   explicitly versioned heading transform for sector labels. Compare
   exact Python/C++/Java masks for mixed heights, negative coordinates,
   unknown terrain, block updates and delayed opponent poses. Benchmark
   decision throughput before increasing the raw patch radius.

Start via a zero-output residual, or zero-initialized input columns on a
new branch, with policy-action and likelihood parity before update one.
Keep the old actor and input path available. Ablate own-only versus
own-plus-opponent context with identical training and held-out geometry.
Benefit needs to show up in fewer unforced falls and better contested
edge recovery, rather than simply higher prediction accuracy for the
next movement report.

## Shared recording proposal

Bedwars Bot already owns trajectory, viewport/entity baselines, inventory
diffs and world-belief publications. Its default recorder is opt-in and
currently limited to unshared single-player. SwordBot's schema-2 combat
recorder adds tick/input timing, cached pick, policy choice, C0A/C02,
sprint and item-use traffic, S12 and tracker receipts, plus a separate
loopback server agent for authoritative hits and round outcomes.
These have different data and authorization scopes.

Adopt the Bedwars Bot JSONL/gzip envelope as an offline interchange
contract. Keep both raw inputs and sidecars intact and ship two adapters
before sharing any runtime module. Use schema version, session-scoped
entity IDs, per-source sequence, monotonic capture and publication clocks,
client tick/phase, source authority and optional experimental round ID.
Keep original monotonic clocks and align independent clients through
explicit round/packet anchors with uncertainty bounds. Unknown, stale,
dropped and complete coverage need distinct states.

Reuse existing geometry checkpoints for client-visible chunk/section
baselines and ordered block deltas, and existing inventory/equipment
and entity baseline/diff formats. Add typed block interaction intent,
locally observed placement/break result and optional independently
verified acknowledgement. Add typed combat stages for policy proposal,
per-head filter reason, applied key edges, held bindings/axes, cached
pick, generated/received packets, damage/velocity feedback and active
blocking/sprint/jump state. Record controller version, weight digest,
capture configuration and actual in-scope CPS and round bounds. Keep
privileged server outcomes in a separate labelled stream and prohibit
their use as decision inputs. Delayed publication never backdates
evidence. Omit names, addresses, chat contents, credentials and
unbound input from the normalized format. Add explicit gap/footer
semantics and session-level train/eval splits. Existing permissions
remain independent of the format.

## Next training configuration and costs

Use A-low245 and B-low245 as starting policies. Keep Cont611, both
overnight references and contested-edge checkpoints archived in the
league. Preserve terminal reward, corrected blocking, unbreakable
swords, longer P4 fights, the existing independent lower-CPS-focused
distribution, asymmetric latency, action masks and all independent
controls. Try a bounded matched 12M decisions per lineage against
the current observation/curriculum before a sustained launch. Keep
10% flat rehearsal. In the remaining assignments, start A at 60%
bounded flat, 20% platforms (half elongated), 15% contested edges
and 5% wide bridges. Let B use the same mix with 5 points of bounded
flat reassigned to wide ledges. Cross varied starts over 6/10/15/20
blocks with static, closing, lateral and retreating targets. The
15–20-block starts should be a minority within each compatible large
course, with no special action filtering or reward for simply moving.

Progress independently. Compare against the frozen initializer in
all CPS bands and inspect confidence across seeds, asymmetric caps,
equipment and latency. Gate on flat and high-CPS retention, unforced
void deaths, contested-edge outcome and standardized repeated
knockback survival. Add actual sprint-jump pursuit against retreaters
as a separate probe from the mutual closure test. Prioritize wins,
losses and timeouts over action-frequency changes or small differences
in this panel. Reserve the sealed promotion holdout for final selection.

Implementation estimates, excluding time waiting for live sessions:

| Milestone | Estimate |
|---|---:|
| Elongated spawn mixing, arena admission and local fall adjudication with parity | 0.5–1 day |
| Multiscale reference encoder, missing-data fixtures and neutral migration | 1–2 days |
| Cached native and Java encoders, cross-runtime differential and speed checks | 2–4 days |
| Shared-format converters, offline integrity suite and one permitted localhost validation | 2–4 days |
| Terrain matchup gates and independent matched pilot wiring | 1–2 days |

These are rough engineering estimates. No training, observation schema
migration or multiplayer recording was started.

## Throughput profile

The latest production run recorded 45,967 combined learner decisions/s
as the final active median and 39,636/s including the trainer's working
evaluations. It spent 690.2 s in collection, 686.4 s in PPO and 132.3 s
in evaluation. The offline final review is outside this wall counter.
Across 20 sampled profile rounds, worker totals were 26.50 s in V2
inference, 15.54 s in historical inference, 25.10 s in dispatch, 12.33 s
in C++ simulation and 11.63 s in packing. These are sums across parallel
workers. The peak individual worker was 528 MiB. The sampled learner
spent 10.30 s in forward/likelihood work, 7.36 s in backward and clipping,
2.53 s in Adam, and 1.48 s preparing minibatches.

A separate disposable benchmark exercised the archived initial policies,
stage 2 and a 1,536 × 32 fragment, at four Torch learner threads, across
three collection-plus-PPO updates per shard count. It wrote no weights.
This is a different checkpoint mix and terrain setup from the production
run. Use the comparison within this probe for scaling and the saved
production profile for actual throughput expectations.

| Shards | Median decisions/s | Collection/update | PPO/update | Learner peak | Highest worker peak |
|---:|---:|---:|---:|---:|---:|
| 4 | 28,308 | 0.875 s | 0.874 s | 1,057 MiB | 623 MiB |
| 6 | 29,597 | 0.751 s | 0.888 s | 1,111 MiB | 571 MiB |

Six shards cut collection by about 14% in this probe, for only about
5% end-to-end gain. PPO forward/likelihood alone took about 0.42 seconds
per update. Prioritize thinner observation/dispatch and batch grouping
for archived policies, then allocation-free PPO minibatch preparation and
profiled forward/likelihood fusion with loss and optimizer parity. The
raw native event core is a smaller target than those stages. Keep six
shards as the baseline and repeat profiling after adding terrain encoding.
At the production wall rate, each 12M-per-lineage arm would take roughly
10 minutes of trainer time, before additional independent comparisons
and the cost of the widened encoder. Measure a preflight before setting
a sustained budget.

## Reproducibility

Run from the terrain worktree into a fresh output directory.

```sh
PY=../SwordBot/out/rl-venv/bin/python
"$PY" -B -m learning.checkpoint_behavior out/checkpoint-behavior-repeat --pairs 6 --workers 8
"$PY" -B -m learning.checkpoint_behavior_report out/checkpoint-behavior-repeat/bouts.jsonl \
  >out/checkpoint-behavior-repeat/metrics.jsonl
"$PY" -B -m learning.checkpoint_behavior_report --live \
  out/combat-integrity-polysprint-off/oneclient-{1,2}.jsonl
```

The completed audit is in `out/checkpoint-behavior-v1`, which also contains
both PPO microbenchmark profiles and the local arena command export.
The probe used this command for each worker count:

```sh
for shards in 4 6; do
  "$PY" -B -m learning.native_pool_benchmark \
    ../SwordBot-native-tracker/out/sustained-v2-native-overnight-20261230-b \
    --library out/wave-terrain-abi12.so --artifact-root ../SwordBot-native-tracker \
    --backend shards --league-mix --curriculum-stage 2 --terrain-radius 2 \
    --enchanted-kits --p4-script-weight 3 --unbreakable-equipment --synchronize-blocking \
    --width 1536 --length 32 --threads 4 --workers "$shards" --repeats 3
done
```

The full regression suite passed 307 Python tests and the Java controls.
