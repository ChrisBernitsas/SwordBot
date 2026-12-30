# Re-entry cycle, resident throughput and terrain gates

ReentryPressure, ReentrySelective and Tuned Spacer remain separate. All runs
used offline or loopback infrastructure. Models and recordings remain local.
The final promotion holdout stayed sealed.

## Complete-duel search

The finite-state opponent uses applied client poses, closure, grounded state,
view angle, vertical motion and the normal pick. It sprints away, turns back,
sprint-jumps, can release W before contact, and attempts a descending hit before
backing up and turning away again. A held sword must release before a later
attack can dispatch. A fresh use press can follow an attack in the same tick.
Every attack goes through normal targeting, packet dispatch, admission and
hurt resistance. The literal starting configuration went 2–14.

The [previous restored-state diagnostic](NATIVE-TERRAIN-SPECIALISTS.md#recorded-state-counterfactuals)
matched accepted-hit counts on 6/10 cuts with 1.06 HP mean absolute damage-margin
error. This time we selected on full-duel outcome, with damage margin as the
tiebreaker. The first 1,428 bouts used zero transport delay and independent
jittered client clocks. Another 980 used disjoint seeds, mirrored roles,
directional RTT splits with jitter, mixed and diamond gear, three start-distance
bands, and 6/12/30 CPS for the specialist and modern rival. Script and legacy
controls retain their original cadence. The 400-server-tick cap is a scored
timeout in these comparisons.

| Arm | Zero-delay selection W–L–T | Fresh asymmetric V2 W–L–T | General W–L–T |
|---|---:|---:|---:|
| ReentryCycle | 30–26–24 (52.5%) | 36–40–20 (47.9%) | 47–33–20 (57.0%) |
| ReentryCycleEarly | 29–27–24 (51.3%) | 37–33–26 (52.1%) | 47–33–20 (57.0%) |
| ReentryPressure | — | 46–40–10 (53.1%) | 45–44–11 (50.5%) |
| ReentrySelective | — | 44–42–10 (51.0%) | 42–45–13 (48.5%) |
| Tuned Spacer | — | 34–46–16 (43.8%) | 41–33–26 (54.0%) |

Percentages give half credit to timeouts. There were zero draws. General
opponents were Max, Fixed, P4, FourRule and B-73907. Each cycle went 11–6–3
against Max and P4 and 7–9–4 against Fixed. Early went 12–4–8 (66.7%) against
sampled B162 and 8–9–7 (47.9%) against sampled A162. At 30 CPS it went
4–8–4 across both sampled anchors. Against both greedy anchors it went
17–20–11 (46.9%). This is a useful specialist, without a consistent edge
against both learned anchors.

| Fresh asymmetric V2 measure | Cycle | CycleEarly | Pressure | Selective | Spacer |
|---|---:|---:|---:|---:|---:|
| Taps per simulated second | 0.389 | 0.407 | 1.166 | 0.683 | 0.554 |
| Applied HP per click | 3.15 | 2.93 | 1.35 | 2.30 | 2.18 |
| Accepted hits that were critical | 99.6% | 70.1% | 42.5% | 28.2% | 79.6% |
| Exit completed at requested gap | 43.0% | 39.4% | — | — | — |
| Incoming HP per approach/recovery window | 1.21 | 1.11 | — | — | — |

Completion uses client-visible center distance at turn-back. The denominator
includes openers and exits that reach the 40-decision guard. Incoming HP for
the re-entry window counts accepted damage and overrides from approach through
recovery. The whole-duel totals also include damage during the exit. CPS is
across the full bout.

The 320-bout paired ablation compared eight settings at zero added delay.
Its parent went 10–14–16. Removing post-attack block raised incoming HP per
entry from 2.12 to 2.49 (11–18–11). Adding pre-contact block went 11–12–17.
Backing later went 13–14–13. Turning out sooner cut incoming HP per entry
to 1.83 and went 12–17–11. Holding W to 1.8 blocks increased accepted sprint
hits from 162 to 200 across 40 bouts, with the same 10–14–16 result. Holding
the sprint key after W release went 9–15–16 with 155 sprint hits. These
are end-to-end interventions. S changes movement acceleration, and local
attack slowdown, S12, and sprint restart still follow the actual simulator
clocks and handlers. The back-delay settings 0 and 1 both start S on the next
recovery decision. The delay-4 ablation changes that transition. These results
do not establish a universally best exchange sequence.

The reproducible commands below retain parameter manifests and every bout.
The original results are in **out/reentry-cycle-v1** and
**out/reentry-cycle-mechanics-v1**.

```sh
PY=../SwordBot/out/rl-venv/bin/python
RUN=out/sustained-v2-native-overnight-20261230-b
"$PY" -B -m learning.reentry_cycle_search "$RUN" out/reentry-cycle-repeat --workers 6
"$PY" -B -m learning.reentry_cycle_search "$RUN" out/reentry-cycle-mechanics-repeat --workers 6 --mechanics
```

## End-to-end throughput

M4 Mac16,1, 24 GiB, PyTorch 2.9.1. Warm medians include complete collection
and PPO with disposable in-memory updates. Objectives, minibatches, epochs,
optimizer, and seeded streams are unchanged.

| Shards × arenas | Fragment | Learner threads | Ticks/s | Collection / PPO | Workload |
|---|---:|---:|---:|---:|---|
| 4 × 256 | 32 | 2 | 50,319 | 0.354 / 0.297 s | previous league |
| 4 × 256 | 64 | 4 | 51,879 | 0.712 / 0.567 s | previous league |
| 4 × 384 | 32 | 4 | 53,278 | 0.505 / 0.424 s | previous league |
| 6 × 256 | 32 | 4 | 56,352 | 0.450 / 0.429 s | previous league |
| 8 × 192 | 32 | 4 | 53,605 | 0.489 / 0.463 s | previous league |
| 4 × 256 | 96 | 4 | 52,200 | 1.042 / 0.847 s | previous league |
| 6 × 256 | 32 | 4 | 54,322 | 0.477 / 0.436 s | scalar legacy sampling |
| 6 × 256 | 32 | 4 | 56,367 | 0.441 / 0.436 s | batched legacy sampling |
| 6 × 256 | 32 | 4 | **66,388** | **0.326 / 0.419 s** | proposed peer-heavy mix |

The last three rows each cover seven updates. The changed mix reduces the share
of archived inference. Legacy feed-forward models use the same independent CPU
generator calls with a batched categorical argmax. Conditional and recurrent
policies keep their established paths. Median worker historical inference fell
from 0.148 s to 0.100 s. Direct writes to shared fragment buffers cut summed peak
worker RSS from 3,333 to 3,106 MiB in a matched copy test, with essentially tied
throughput (55.0k vs 55.1k). Parent RSS was about 960 MiB. Summed RSS can double
count shared pages. Giving each worker two threads was slower, 52.2k vs 55.1k.

A representative worker used 0.45 CPU seconds per update, with around 0.10 s
dispatch, 0.15 s historical inference, 0.057 s V2 inference and 0.042 s native
stepping before batched legacy sampling. The learner used about 1.6 CPU-seconds
per elapsed second of PPO. Workers wait during the learner update. The parent
barrier includes the slowest worker and lasts roughly the collection phase.
We did not measure hardware memory-bandwidth counters. At 0.419 s for PPO on
about 49k decisions, instantaneous collection would still cap the tested shape
near 117k decisions/s. Both learner and collector need further work to hit 100k.

CPU inference including sampling led MPS at 1,024 rows (1.14 vs 4.02 ms) and
4,096 rows (2.62 vs 4.90 ms). MPS forward alone led at 4,096 rows (0.61 vs
1.05 ms). All picks matched and max joint likelihood error was 5.73e-6.
Linux/CUDA were not benchmarked. A CUDA/Colab option would require a local
C++20 build, persistent device buffers and amortized inference/sampling across
shards. Lower dispatch and PPO time on the current host remains the priority.
Use the benchmark's --league-mix, --scalar-multinomial and --copy-output
switches to compare the production mix and fallbacks. Raw profiles are in
**out/resident-next-bench**.

## Terrain and administrative termination

The resident pool retains platforms, bridges, floor holes, ledges, full-block
walls, occlusion, edge sneak and void elimination. The optional local-voxels-v1
feature has subcell XYZ and known/solid pairs over a five-layer window. Radius
two supplies 253 floats. Applied player feet anchor the grid. The static model
assumes local cells are loaded. The Python API can mark unknown cells. A
zero-output terrain residual preserves the base V2 distribution and action
mask at migration. The optional reference guard brakes near projected
unsupported movement using the known map. No terrain policy has been trained.

An administrative cutoff saves the client-visible row and critic inputs
from the old arena at the cutoff server boundary. It applies no subsequent
packets and samples no extra decision. The saved value contributes once,
with zero defeat reward and a GAE trace break across the reset. Ordinary
rollout cuts still park at the next causal learner decision. Death, scored
timeouts and void retain prior behavior. Pool clocks require finite
deadlines. Use the existing open native wave and Python for natural-termination
experiments. ABI 7 needs a rebuilt shared library. Actor checkpoint shapes
are unchanged unless using the optional terrain residual.

For block placement and breaking, keep the authoritative map separate from
each client's applied map. Add timestamped inventory, selected slots,
block-state IDs and updates with a client-known mask. Reuse geometry for
placement reach, cover, head hitters and altered supports. Record attempt,
acceptance and stack changes separately. Wool, shears and partial shapes
need their own mapped and live checks. Step-up, fall damage, mutable blocks
and local route planning remain pending.

All 286 tests passed. One versus four shards matched 16,384 decisions and
109 completed fights, with maximum joint log-probability error 1.91e-6 and
actor, critic and Adam state agreement within tolerance. The recorded combat
checks replayed 554 exact S12 vectors with zero admission, resistance or
wire-presence mismatches when using the managed-round PvP gate. The known nine
local block-use state differences over 1,513 replay ticks remain.

The authorized vanilla JAR exactly matched 516 AxisAlignedBB clipping cases.
A disposable vanilla 1.8.9 diagnostic server started on loopback and stopped
cleanly. The lab and diagnostic JARs built. Neither client was driven. The
first player-driven terrain gate remains pending.

### First live edge trial

1. From this worktree, with both clients closed, install the lab JAR using
   `python3 -B -m diagnostics.click_burst deploy`. Start
   `bash server.sh --duel-trace --isolated-world` and connect both clients
   through localhost. Use this disposable world only.
2. Put both players in Spectator and teleport them near
   `-442.5 6 -623.5`. Run `python3 -B -m diagnostics.terrain_lab commands`
   and paste its output into the server console. Save the output of
   `python3 -B -m diagnostics.terrain_lab layout > out/terrain-bridge.json`.
3. Put the mover in Survival at `-442.50 4 -616.50 -90 0`. Park the observer
   at `-442.50 4 -623.50 0 0`. Start both passive recordings with J.
   Hold sneak and W for two seconds and release both. After a pause, reset
   the mover to the same pose and hold W without sneak for one second.
   Let the fall play out. Stop both recordings with J, then stop the
   server normally.

This isolates support, the first airborne tick and descent to the void
threshold before testing melee. The [later knockback and bridge seam
trials](TERRAIN-STAGE1.md#prepared-localhost-validation) build on it. Compare
first crossing of −64 separately from vanilla void damage and actual death.

## Prepared league launch

A162 and B162 keep their independent lineage weights, actor optimizers and
privileged critics. The two rollouts in each synchronous update share one
snapshot generation. The mix is **55% current self/peer, 20% rotating
historical/frozen, 5% re-entry specialists, 10% other scripts and 10% close
rehearsal**. New actors are archived separately. Modern roles draw independent
caps with **50% at 30 CPS, 30% uniform 12–29, 20% uniform 4–11**. Original
script and frozen legacy cadence is preserved. All V2 controls stay
available. Equipment, health, distance, clocks and latency vary independently
of policy weight updates. Imitation stays optional.

Use the flat stage first. The working panel has crossed conditions at
6/12/30 CPS in sampled and greedy modes, reciprocal peers, and frozen and
scripted controls. Report wins, losses and timeouts separately, plus pursuit,
approach, spacing, attack sequencing and flat retention. Compare with the
frozen initializers and track strength per million decisions and wall-clock
hour. The default four mirrored pairs are progress checks. Use at least 96
games per important cell and the separate sealed promotion procedure before
promoting a checkpoint.

After the live terrain gate, add wide platforms at a small share with flat
rehearsal. Gate bridges, ledges and wall routes on paired tests for safe
traversal, controlled disengagement, competitive strength and flat skill.
Optional short imitation can help with coordinated pursuit and terrain
movement after direct validation. The launcher below is flat-only. Terrain
assignments and a persistent checkpoint format for the terrain adapter still
need a reviewed launch configuration.

A disposable smoke reached both 256-decision budgets and saved checkpoints
and results. The full plan is **60,014,592 decisions per lineage** or a
two-hour cap. Allow roughly **35–45 minutes** including evaluations at measured
throughput. Server ticks and learner decisions differ due to independent
clocks. Both worker pools stay resident and collect in sequence. Stopping
takes effect at a synchronous update boundary. Saved model and optimizer
states can initialize future work. This runner does not serialize in-flight
arena state for bit-exact restart.

```sh
cd "$HOME/Desktop/Bedwars AI/SwordBot-native-tracker"
PY=../SwordBot/out/rl-venv/bin/python
RUN=out/sustained-v2-native-overnight-20261230-b
OUT=out/resident-league-next
"$PY" -B -c 'from physics.native_event_wave import build; build("out/wave-terrain-next.so")'
"$PY" -B -m learning.resident_league_v2 "$RUN" "$OUT" --library out/wave-terrain-next.so
# When authorized, run the same command with --execute:
"$PY" -B -m learning.resident_league_v2 "$RUN" "$OUT" --library out/wave-terrain-next.so --execute
# In another terminal from this worktree:
tail -f out/resident-league-next/progress.jsonl
tail -n 5 out/resident-league-next/evaluation.jsonl
touch out/resident-league-next/STOP
```
