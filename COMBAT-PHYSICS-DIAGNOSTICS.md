# Combat mechanics and league diagnostics after A223/B223

The frozen A223/B223 checkpoints improve hit selection at 6 CPS relative to
A162/B162. B223 also demonstrates sustained sprint-jump pursuit against a
straight sprinting target that never turns back. The new interventions find
that the local sprint-attack slowdown accounts for a substantial part of both
policies’ strength even at 6 CPS. Fixed movement rules, blanket miss filtering,
and the reported network physics are poor defaults based on this evidence.

## Vanilla, network report, and local parameter experiments

The pinned local Java 1.8.9 JAR confirms `EntityLivingBase.knockBack` (`pr.a`)
divides all three motion components by two, applies the base outward X/Z impulse
and vertical lift, then caps base vertical at the promoted float 0.4. In
`EntityPlayer.attackTargetEntityWithCurrentItem` (`wn.f`), sprint adds yaw-directed
0.5 horizontal and 0.1 vertical after that cap. Fresh hits refresh a resistance
counter of 20, with the regular override branch selected above half that value
in `EntityLivingBase.attackEntityFrom`. At **nine elapsed decrements** the
vanilla counter is 11, so equal damage is still rejected and a stronger hit can
apply only its excess. At ten elapsed decrements a hit can be fresh. Hurt
animation, packet delivery and hit admission are separate.

Hypixel’s published Duels v1.5 announcement says its hit delay changed from
20 to 18 ticks and describes distinct knockback changes by mode. This verifies
that the change was announced. It leaves open the relationship between its
20/18 terminology and the effective 10/9-tick fresh-hit boundary, as well as
current Bedwars behavior on individual servers. The 0.07 sprint lift and 1.0
horizontal divisor remain user-reported hypotheses. Community Duels threads
discuss friction and changes over time, and independent server forks expose
similar knobs with different defaults. Those sources cannot authenticate a
production configuration. [Official Duels update](https://hypixel.net/threads/duels-v1-5-war-spleef-update.5853809/), [Community observations](https://hypixel.net/threads/fix-duels-knockback.5818710/), [SportPaper example](https://github.com/WalrusNetwork/SportPaper/blob/master/sportpaper.yml)

`CombatRules` is passed per duel in Python and per arena/reset in native ABI 8.
The eight parameters are base H and V, sprint H and V, base V cap, H and V
momentum divisors, and effective immunity ticks. Pinned vanilla remains the
default, including the float-derived constants and legacy max-counter rule. A
window of zero selects the legacy rule. A 9-tick override leaves the configured
maximum counter and hurt animation alone and changes its comparison threshold.
The optional localhost agent changes the matching Java operations on player
targets. Server packet ordering, immediate velocity assignment/restore, criticals,
blocking and client-side sprint attack prediction retain their existing paths.
Experimental traces store the actual eight values in their start record.

Same-input replay of the newest controlled server session gives a useful
negative control. Each alternative was evaluated against the same recorded
handler inputs. The predictions do not feed later state.

| Setting | Acceptance mismatches / 3,117 | S12 presence mismatches | Wrong X/Z / 891 shared S12s | Wrong Y / 891 shared S12s |
|---|---:|---:|---:|---:|
| Vanilla | 0 | 0 | 0 | 0 |
| H divisor 1 | 0 | 0 | 519 | 0 |
| Sprint V 0.07 | 0 | 0 | 0 | 659 |
| Nine-tick threshold | 115 | 136 | 0 | 0 |
| All three | 115 | 136 | 519 | 659 |

The biggest X/Z coordinate error was 1,651 wire units (0.2064 blocks/tick).
Changing the divisor from 2 to 1 changes velocity by half its signed pre-hit
component. A target moving toward the attacker can take *less* net outward
velocity. A target moving away can take *more*. A stationary control cannot
identify that divisor. In the offline 30-CPS panel, replacing only H retention
changed A223’s ReentryCycleEarly result from 19–11–6 to 16–10–10, and B223’s
from 24–9–3 to 26–8–2. Pooling the four Max/re-entry cells, vanilla was
99–36–9, H-only was 99–33–12, and the combined profile was 107–27–10.
Each cell has 36 bouts. This is matchup sensitivity, with no production-network
inference.

### Localhost acquisition plan

Start with pinned vanilla, then repeat each one-factor override. Keep player
identities, signed heading, weapon, equipment, and packet-delay settings fixed.
Use an isolated world and capture both clients plus the authoritative trace.
After each trial, press **J** to stop the active passive recorder on both clients
before quitting. Preserve the byte-for-byte captures.

1. **Baseline and sprint lift.** Target stands still on level ground. Align
   attacker feet and yaw. Make ten isolated no-sprint hits and ten separately
   labelled sprint hits, with full recovery. Check the server sprint bit and
   raw S12. Compare the same replays with `sprint_vertical=.07`.
2. **Momentum.** Use separately labelled stationary, approaching, receding and
   lateral motions, including some airborne moving samples. Allow only one
   hit per trial. Group by signed pre-hit server velocity projected onto the
   outward axis and by sprint flag. Regress both X/Z residual coordinates on
   their pre-hit velocities after subtracting direction and yaw impulses. A
   slope of 0.5 versus 1.0 is the contrast. Include overshoots, collisions
   and near-overlaps in raw evidence and mark them separately.
3. **Immunity.** With the same weapon, stay aligned and collect failed and
   successful attempts whose handlers are 8, 9, 10 and 11 server counter steps
   apart. Then repeat with a stronger follow-up. Count attempts, accepted
   damage, and new velocity separately. Confirm elapsed decrements in the
   trace since wall time and client hurt animation can disagree. Use short
   latency-free local trials first, then repeat key phases with asymmetric
   delay. Exact client clicks need only populate the target bins. The observed
   handler timestamps and counters determine bin membership.
4. **Permitted passive evidence.** Use Hypixel's built-in replay or game video
   under its rules for any off-localhost comparison. Record mode, date,
   visible equipment and confidence, and keep Bedwars and Duels separate.
   Look for first-hit trajectories and repeated exchanges by signed target
   motion. Video generally cannot recover S12, server motion or rejected hit
   handlers. A packet-level public capture would require separate confirmed
   permission for those exact tools and conditions. No agent or automated
   input is needed beyond the owned localhost lab. [Allowed modifications](https://support.hypixel.net/hc/en-us/articles/6472550754962-Hypixel-Allowed-Modifications), [Built-in replay](https://support.hypixel.net/hc/en-us/articles/4411166834834-About-the-Hypixel-Replay-System-and-Atlas)

Local commands from the native worktree, one server at a time:

```sh
bash diagnostics/check_local_combat_rules.sh
bash server.sh --duel-trace --isolated-world
# Repeat the controls with the combined hypothesis. Use a single changed field for isolation.
SWORDBOT_LOCAL_COMBAT_RULES=0.4000000059604645,0.4000000059604645,0.5,0.07,0.4000000059604645,1,2,9 \
  bash server.sh --duel-trace --isolated-world
```

The same environment variable works with direct `bash server.sh --fixed-rounds
HUMAN BOT` on loopback. Python can evaluate the same preset via
`DuelConfig(combat_rules=REPORTED_HYPOTHESIS)`. Rebuild the native library for
ABI 8. Existing actors, observations and all training defaults stay compatible.
For future domain randomization, start with opt-in sensitivity cells H divisor
1/1.5/2, V bonus .07/.085/.10, fresh boundary 9/10, crossed with independent
directional latency. Keep separate per-knob and combined cells. Treat that as a
robustness bracket. Validate locally before including it in training and keep
vanilla the majority until transferable evidence warrants a change.

## Frozen-policy counterfactuals

The fresh diagnostic bank uses seed 2012280000 and above, mirrored roles,
varied armor and starting distances, and crossed 0/0, 40/100 and 100/40 transport
RTTs. The principal sampled panel ran 2,592 full duels, including physics and
lateral probes. Paired arms use the same source policy, seed, conditions and
random draw indices. Interventions change actions before budget spend and history
update. One exception applies the original local sprint-clear event but
restores local pre-attack velocity for the evaluated actor only. The server and
rival still follow regular rules. Divergence in later observations is expected.
Outcomes below are policy wins/losses/timeouts. Small samples are diagnostic.

| Max and ReentryCycleEarly, pooled A/B | 6 CPS W–L–T | Actual CPS | 30 CPS W–L–T | Actual CPS |
|---|---:|---:|---:|---:|
| Unchanged | 72–51–21 | 5.01 | 99–36–9 | 24.70 |
| Keep pre-attack local horizontal motion | 49–68–27 | 4.97 | 66–59–19 | 24.39 |
| One press per tick | 76–47–21 | 4.92 | 102–32–10 | 19.61 |
| Send presses only with a current predicted entity pick | 84–40–20 | 1.86 | 91–34–19 | 7.96 |
| Suppress attack, sneak and use only at six blocks or more | 76–52–16 | 3.46 | 105–30–9 | 19.35 |
| Remove jumps | 67–56–21 | 4.63 | 90–40–14 | 25.35 |
| Remove jump requests at first decision within 50 ms of newly applied S12 | 65–59–20 | 4.92 | 95–38–11 | 24.64 |

The slowdown contrast includes accepted and rejected client attacks. It
establishes dependence on the local mechanic in this matchup sample. Deliberate
timing remains unresolved. With timeouts scored as half credit, removing
local slowdown reduced paired score by 13.9 points at 6 CPS and 19.4 points at
30 CPS (95% scenario-seed bootstrap intervals −21.5 to −6.6 and −28.8 to
−10.8). The one-press intervention was +2.8 and +2.4 points, with both intervals
including zero. The bootstrap uses 4,000 resamples, RNG seed 23, and groups all
mirrors, lineages and opponents by scenario seed. The one-press contrast
reduces bursts and also reduces achieved CPS. It suggests that several of the
benefits of high CPS can survive without same-tick bursts. The pick gate cuts
CPS more severely and changes subsequent budget availability. It improved
scores at six CPS, especially against the re-entry specialist, and hurt
re-entry outcomes at 30. The real held-budget and latencies should remain
features of evaluation. No filter is enabled by default.

The unchanged policies kept W down on 98–99% of non-fleeing contact decisions.
At distances of at least six blocks while the opponent was moving away,
forward was held on 85% of baseline six-CPS decisions and about 92% at 30 CPS.
Jump request rates were about 45% and 53% there, so raw jumping is not a
pursuit success measure. The prior non-returning whole-duel test found B223
greedy at 6 CPS reached 30/32 continuous sprint targets and A223 greedy reached
0/32. B223 sampled reached 28/32 at 6 and 32/32 at 30. A223 sampled reached
6/32 and 18/32. These are causal closure outcomes with real sprint takeoffs.
Exact intentional jump-reset timing is less clear. The first-applied-velocity
jump intervention affected 201 A223 actions and 13 B223 actions against Max
at six CPS, with A223 losing four wins and B223 unchanged. It includes presses
that would not launch and cannot prove deliberate reset. A melee landing and
displacement experiment still has value.

At six blocks or more with no active flee signature, baseline six-CPS policies
requested block on 19.0%, sneak on 16.5%, and pitched upward beyond 20°
on 18.4% of decisions. In the corresponding 30-CPS panel the rates were
7.3%, 4.7%, and 11.9%. The diagnostic stores action counts separately for
contact, intermediate distance and far, with the observed opponent moving away
or otherwise. It does not identify intents from the sign of a pitch or infer a
look error from a sky-facing camera alone. The effect of caps and histories on
these heads is real. High entropy, missing context and learning credit remain
possible explanations. The existing autoregressive/recurrent pilots gave no
robust sampled direct gain. Prefer achievable pursuit, varied approach starts,
and separate action probes over global penalties. Try short selective imitation
for an independently validated coordinated skill, then remove the teacher.
Reserve hierarchical control for a demonstrated benefit on multi-goal terrain
tasks, with interruptible skills and independent base controls.

### Lateral movement

B223's other heads remain active in each intervention. The straight control
suppresses lateral keys. Alternate flips every seven ticks inside the contact
band. Circle holds a seeded lateral direction while keeping the actor's usual
longitudinal keys and aim. Counter selects direction based on delayed opponent
lateral travel. No forced action takes effect beyond the lateral band except
straight’s removal of default lateral movement. Each cell has 36 bouts.

| Rival | Unchanged | Straight | Alternate | Circle | Counter |
|---|---:|---:|---:|---:|---:|
| Easy | 29–7–0 | 29–7–0 | 29–7–0 | 31–5–0 | 29–7–0 |
| Hard | 27–9–0 | 27–9–0 | 27–9–0 | 27–9–0 | 25–11–0 |
| A223 sampled | 18–18–0 | 18–18–0 | 16–20–0 | 11–25–0 | 14–22–0 |

Against Easy, holding a lateral direction traded with a larger mean damage
margin than straight (+8.80 vs +6.09 HP). Against A223 the same direction lost
seven wins and changed the margin from +0.01 to −2.37 HP. Actual B223 CPS
against A223 remained about 24.6–24.7 across all four movement changes. Lateral
movement can alter reach opportunities without changing the hitbox or nominal
reach, because it changes closure, bearing rate, what the opponent last saw and
the movement vector used on receiving knockback. This panel exercises those
effects with different tracker capabilities, but also changes opponents’ attack
rules between Easy and Hard. An isolated aim-speed/reaction/noise sweep with
otherwise identical rivals is needed before attributing the effect to tracking.
Use the row-level seed, kit and RTT fields for follow-up rather than selecting
a universal strafe cadence. Do not reward strafing directly.

### Re-entry and counters

The latest live capture retains every excursion, including 216 with no sampled
outward input. Separate geometric range breaks from evidenced turn/runs or
backpedals. Among the two sets of seven completed labelled re-entries, the
human had a positive damage margin in five of each. In the turn/run group the
bot landed exactly one reply in all seven. A human critical occurred four
times, with three positive margins. In the backpedal group human critical plus
one reply scored three positive margins in three, and critical plus two replies
scored one in one. This sample has only **one** two-hit return and does not
establish what caused the second hit. The older restored-input match rate of
6/10 and the volatility of phase and collision still limit exact live-state
reconstruction. A deliberate re-entry is better studied on complete duels.

Two bounded opponent variants use the same ReentryCycleEarly seed: block on
approach and after attack within a narrow pre-entry band, and delay turning away
to permit four more backpedal ticks. Both remain separate offline diagnostic
variants. The earlier guard produced comparable aggregate results and longer
backstep was inconsistent by lineage/CPS. Neither merits replacing the validated
specialists. Retain the old pressure, selective, tuned-spacing and human variants.

| Tested counter vs HumanReentryLive and ReentryCycleEarly, pooled A/B | 6 CPS W–L–T | 30 CPS W–L–T |
|---|---:|---:|
| Unchanged | 43–31–22 | 66–19–11 |
| Sprint-jump and lead the retreating target's delayed visible motion | 48–25–23 | 74–14–8 |
| Backpedal against the near airborne approach | 16–45–35 | 40–30–26 |
| Raise block during a near descending approach | 42–32–22 | 62–19–15 |

The intercept rule gained 5.7 score points at six CPS and 6.8 at 30 (95%
scenario-seed intervals −1.6 to +14.1 and +2.6 to +11.5). It improved mean damage margin from +0.47 to +2.67 HP at
six CPS and +5.80 to +7.46 at 30. The biggest 30-CPS gain was in the diagnostic
100 ms learner / 40 ms rival transport stratum (13 to 19 wins in 24 paired
bouts). These are small, seeded scenario cells, with gear, start distance,
and opponent style varying. A second independent bank should verify approach
distance and latency cells before using the rule as an optional teacher.
Denying the critical by sudden backpedaling was much weaker as tested.
The simple guard triggered from delayed state and did not show a win gain.

## Managed live evidence and the earlier client regression

The recent A223/B223 capture has 71 synchronized scored rounds and one abort.
The complete JSON prefix from Lunar and the stopped OneClient and server
recordings are retained. The exact new checkpoint inputs reproduced all
10,505 recorded actor decisions. The rolling limits and three-tap ceiling
matched the recorded decision clocks. Comparative live outcomes across caps
were collected in different rounds, with no random assignment of mode, human
inputs or delay. The largest same-configuration contrast was B223 greedy with
human RTT 40 and bot RTT 80. Against the human it went 0–4–0 at six CPS and
16–0–1 at 20 CPS. This is not a paired causal estimate. The frozen simulation
interventions above isolate several components of the cadence effect.

The human held lateral on 2,277/10,422 tick-end samples (21.8%). The bot was
lateral on 853/10,413 (8.2%) and held forward on 10,325/10,413 (99.2%).
Within three consecutive sampled client tick ends around matched attack
packets, the bot had three W-release-and-return patterns, one S onset, four
sneak onsets and 120 sword-block onsets among 413 accepted and temporally
classifiable attacks. The human had 5/6/0/140 respectively among 434.
These are proximity labels. A weapon becoming active after an attack can be
block-hitting, while only a damage handler with active blocking measures
prevention. The earlier audit measured 72 successful bot blocks and 82.32 HP
of inferred unenchanted mitigation, and 71 accepted sprint clears followed by
an observed sprint restart within 150 ms. W release, server clear, outbound
sprint flag change and immediate local restart are different events. The
actual movement path can clear sprint locally and start it again from held
W/sprint on the same tick. That may leave no C0B stop because the last reported
bit is already on. A damage-rejected attack can still produce the local .6
effect, and it gives no authoritative sprint bonus on the rejected handler.

The combo definition is consecutive accepted damage by the same side with
successive hits at most 20 server ticks apart. Stronger overrides count as
accepted damage. The bot recorded 125 chains of at least two hits (36 at
least three), versus the human’s 57 and 8. The human interrupted 83 two-hit
or longer chains and the bot 50 within the same 20-tick window. A visible
reverse hit is a descriptive interruption. It does not establish a deliberate
escape. The higher rate of bot attack opportunities and damage overrides
contributes to chaining.

On the first exactly attributed tick with received velocity already applied,
the bot sent an attack on 236/366 opportunities (64.5%). The human did so on
130/449 (29.0%). The conservative fit identified 86 bot and 20 human attacks
rejected by defender invulnerability with already applied S12 and local .6
damping before movement. Median predicted first-tick travel reductions were
0.360 and 0.352 blocks, respectively. An attack before the received velocity
is applied may damp the prior vector, and the incoming packet can overwrite
it. This is ordinary local motion prediction exercised with native key input,
independent of the hypothesized server divisor. The effect survives unchanged
in the vanilla and reported profiles. The three significant contributors to the
bot's results are better low-CPS hit yield than A162/B162, a high frequency of
meaningful opportunities at higher caps, and favorable own sprint attack
prediction when those opportunities coincide with applied velocity.

The historical deployment regression remains a separate B162 test at
`iron-wood`. The old and new Java actors at cap 30 had byte-identical
features/logits/actions on 14,284 matched observations and random draws.
The 40/80 ms B162 greedy cell changed from 16–6–2 to 2–1–0, with median
client send-to-handler latency from 45 to 79 ms and negligible change in
requested presses/s. At 40/40 the median was 43 versus 40 ms, and the small
win-rate change ran in a different direction. This identifies changed client
decision/server handler phase under matched proxy delays, without establishing
that any client binary caused it. Some exact legacy pre-inference timestamps
and the underlying Lunar/OneClient release and render/focus settings were
unavailable or uncontrolled. The recent `diamond-wood` A223/B223 data cannot
serve as the other arm of that build comparison. If reproduced live, alternate
the two identified JARs with the same B162 checkpoint, mode, kit, cap, recorded
client versions and frame-limit/focus settings in both latency cells. Score the
C02 phase, matched input fixture and full round outcomes. See the original
[deployment audit](V2-LIVE-CLIENT-REGRESSION.md) and
[resident league review](RESIDENT-LEAGUE-REVIEW.md).

## Completed run and throughput

At iteration 1,221 the completed resident run produced 120,029,184 learner
decisions and 121,263,056 **additional server ticks** across both lineages.
Elapsed wall time was 2,300.68 s, giving 52.17k learner decisions/s and 52.71k
server ticks/s inclusive. Reconstructing the collection-plus-PPO intervals
from each logged round's ticks and rate gives 2,021.86 s, or 59.37k learner
decisions/s and 59.98k server ticks/s. Median per-round active rate was 62.39k
server ticks/s. The other 278.82 s (12.1%) cover evaluations, serialization,
startup and bookkeeping. The run wrote 672 evaluation cells. It did not
record phase-separated timing, hardware core utilization, queue wait or RSS,
so the 278.82 s cannot be apportioned exactly to evaluations and checkpointing.

The closest archived seven-update profile with the same six-shard width-1536,
length-32, peer-heavy configuration measured 66.39k median server ticks/s.
Collection/PPO took 326/419 ms per update. The collection barrier including
worker work took 323 ms, and combining fragments took 3 ms. That barrier is
not 323 ms of idle. Workers spent a median 314 CPU-ms each during collection,
or about 96% of one logical core over that window. PPO's process spent a median
668 CPU-ms in about 419 ms of wall time (~1.6 cores). Rollout workers wait
through these synchronous PPO updates. Median worker stage times were 74 ms
dispatch, 44 native simulation, 42 packing, 61 current peer/actor inference,
35 historical inference, 27 preparing sampling inputs and 28 initialization.
Those are medians of each worker distribution and need not sum to the barrier.
PPO was about 31 ms preparation, 198 forward/likelihood/entropy, 145 backward
and clipping, and 41 Adam. The benchmark observed ~0.94 GiB parent peak RSS and
~3.0 GiB summed worker peaks, which may double-count shared buffers.

A bounded ABI 8 vanilla-default smoke ran three full collection + PPO updates
at six shards, width 1,536 and fragment 32. It measured 66.04–67.51k server
ticks/s, median 67.12k (326 ms collection and 417 ms PPO). This is consistent
with the earlier profile. Three updates do not establish a speedup or reproduce
steady-state memory. Raw output is `out/combat-physics-abi8-bench.jsonl`.

The public 296,159 environment steps/s includes collection and PPO on an M4
Max with 32,768 arenas and 128 ticks per rollout (~4.19M duel-ticks/update).
SwordBot's completed run used 1,536 arenas, 32 learner decisions/arena/update,
and per-connection causal packet delivery, tracked observations, damage
overrides, blocking, and full click budgets. The published NumPy engine
approximates targeting and immunity and allows privileged scripted rivals.
Its 2.44M figure is simulator-only. Even comparing the upstream 296k to our
same-unit 60k active server rate is a workload comparison. Statistical throughput
should use **learner decisions**, rather than count both player actions as
separate simulated ticks. [Upstream implementation and benchmark](https://github.com/robbiebusinessacc/rl-mc-pvp-bot/blob/f9182eac4f2402c7ddbbaa9c237e18939f060f6d/docs/04-controller.md)

Prior CPU batches beat MPS when sampling and input/output were included at
1,024 and 4,096 rows. MPS forward alone edged CPU at 4,096. Prioritize batching
scripted dispatch and reusing fragment/training tensors. Profile the likelihood
and entropy forward path before fusing anything that changes its arithmetic.
Benchmark grad, optimizer and policy snapshot parity. A trial that reduced
both collection and PPO time by 25% would move the profiled 66k toward 88k
before evaluation. At the current shape, even zero collection time caps
synchronous throughput around 117k server ticks/s. Pipelining can overlap
inference requests and double-buffer outputs for a fixed snapshot. Overlapping
collection with *next-generation* PPO would add policy staleness and requires a
separate learning comparison. Measure p95 shard wait, actual learner stage
times, evaluation/checkpoint time and allocated bytes in the next bounded
profile. Consider low-cost Linux CPU for evaluation shards first. CUDA or
Colab are worth a short offline A/B when persistent batches are regularly
several thousand rows including sampling, and availability and parity are
established. Do not project its speed from MPS kernel timings.

## Recommended next milestone

- Keep A223/B223 as separate initializers, alongside permanent 162M and V3/V4
  references and the existing historical pool. Use frozen peer snapshots
  during collection. Keep approximately 55% peer matches, 20% historical,
  5% older reference rehearsal, 10% specialists and 10% other validated
  scripts. Include observation-only intercept and early-re-entry probes as
  diagnostic opponents before allocating curriculum weight. Keep the sealed
  promotion panel separate.
- Retain the 50% at 30 CPS, 30% middle and 20% low-CPS allocation. Randomize
  kits, start distances, and the two transport directions independently from
  CPS and opponent family. Keep terminal-only reward and all validated actions.
  Ask whether an intervention can eliminate an avoidable loss before adding
  any auxiliary reward. If pursuit stays weak in A, compare a small selective
  interception bootstrap with unrestricted PPO from the same checkpoint.
- As a proposed first sustained stage use a budget of roughly 120M additional
  decisions per lineage or a 90-minute wall cap. At 52.17k combined decisions/s
  this is about 77 minutes with similar checkpoint/evaluation overhead. Archive
  both lineages, measure wins, losses and timeouts independently in mirrored
  evaluations, and report slopes per million decisions and per hour through
  intermediate checkpoints. Use at least 96 fights in important promotion
  cells for direct strength, low and high CPS, and worst-case re-entry/equipment.
  The existing resident runner is wired for the original 162M source. Preparing
  a reviewed A223/B223 continuation with both optimizer states and source
  archive lineage is a subsequent launch change. Its previous snapshots did
  not contain in-flight arenas for a bit-exact restart.
- Continue terrain in parallel. Run the already prepared [edge and sneak
  control](RESIDENT-LEAGUE-REVIEW.md#first-live-terrain-trial), then repeat with
  a single edge hit before adding bridges and ledge/wall tests. The same
  geometry command has `--layout bridge`, `--layout ledge` and `--layout wall`.
  Check packet and movement ordering on falls and retained local sprint
  motion. Once validated, use a small wide-platform share and flat rehearsal,
  gate narrow bridges and elevation, and distinguish void deaths from
  administrative truncation. For block mechanics, begin with deterministic
  read-only face/ray/occupancy checks and a single stationary wool-place
  control, then stateful placement/breaking under latency and collision
  differential replay. Keep the native static path independent until a
  mutable world and client-visible block update contract pass replay.
- Prior art supports a diverse league of historical and exploiter opponents
  and large-scale learning, not a specific combat action filter. TenetOne
  and MinecraftRL inform local 1.8.9 reference and validation workflows.
  MineStudio/MineRL inform video demonstrations, memory, and controllable
  multi-task worlds at a different fidelity and throughput point. See the
  [research registry](RESEARCH.md). [AlphaStar](https://www.nature.com/articles/s41586-019-1724-z), [OpenAI Five](https://arxiv.org/abs/1912.06680), [MineStudio](https://github.com/CraftJarvis/MineStudio), [MinecraftRL](https://github.com/AngelFireLA/MinecraftRL), [TenetOne](https://github.com/zeyadhost/TenetOne)

## Reproduction

From the native worktree:

```sh
PY=../SwordBot/out/rl-venv/bin/python
MODELS=out/resident-league-review-models/models.json
LIVE=out/resident-live-followup
PATH="../SwordBot/out/rl-venv/bin:$PATH" bash test.sh
bash diagnostics/check_local_combat_rules.sh
"$PY" -B -m diagnostics.combat_rules_replay "$LIVE/raw/server.jsonl"
"$PY" -B -m diagnostics.live_technique_audit "$LIVE"
"$PY" -B -m learning.combat_technique_probe "$MODELS" out/technique-new.jsonl --pairs 18
"$PY" -B -m learning.combat_technique_probe "$MODELS" out/counters-new.jsonl --pairs 12 --reentry-counters
"$PY" -B -m learning.combat_technique_probe "$MODELS" out/cycle-new.jsonl --pairs 18 --reentry-candidates
```

Outputs from this pass are `out/combat-technique-probe.jsonl`,
`out/combat-technique-reentry-counters.jsonl`,
`out/combat-technique-reentry-candidates-matched.jsonl`,
`out/combat-rules-replay.json` and `out/combat-live-technique.json`. The pinned Java
test exercises actual base knockback with and without the override. An isolated
loopback server booted with the full profile and recorded it in a clean trace.
The automated suite includes custom-rule Python/native packet and outcome parity
as well as default replay. Manual profile comparisons and new terrain captures
remain pending. No model, checkpoint, raw recording or promotion bank changed.
