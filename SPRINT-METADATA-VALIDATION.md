# Sprint metadata, cadence and independent combat controls

## Accepted and rejected attacks on vanilla

The authorized local mapped 1.8.9 runtime shows these distinct paths.

- `PlayerControllerMP.attackEntity` sends C02, then predicts the attack against
  the remote player entity. `EntityOtherPlayerMP.attackEntityFrom` returns
  true. If the local sprint bit is set, the prediction multiplies X/Z motion
  by 0.6 and calls `setSprinting(false)`. This can happen on a damage-rejected
  C02. Held forward and sprint can start it again in the following local living
  update, within the same client tick. The wire diff is against the last
  reported sprint bit.
- The server checks damage before assigning a sprint bonus and calling
  `setSprinting(false)`. A stronger override can reach this branch. An
  equal-damage hurt-resistance rejection cannot. The server's C02 handler
  does not immediately send a sprint-specific acknowledgment.
- `EntityTrackerEntry.sendMetadataToAllAssociatedPlayers` sends dirty watcher
  objects to tracked clients **and the tracked player**. S1C index 0 stores
  sprint in bit `0x08`; the tracker sends the final dirty byte at its scan.
  A clear followed by a start before the scan can coalesce to a set bit. The
  same tracker path sends S20 for dirty watched attributes. Vanilla's
  `generic.movementSpeed` is watched and carries the sprint modifier.
- `NetHandlerPlayClient.handleEntityMetadata` applies the watcher list to the
  local entity for its own ID. It does not invoke the sprint setter or change
  the local countdown. `handleEntityProperties` applies the attribute
  separately. Neither packet rewrites existing velocity. The next local
  attack reads the watcher bit and can skip the 0.6 multiply if the clear
  reached the main thread first. The previous air acceleration factor still
  belongs to the previous movement tick.

Two protocol fixtures joined a disposable loopback server running the pinned
Mojang server JAR. This exercised server admission, tracker generation and
actual wire delivery. The fixtures sent C0B and C02 and did not exercise native
mouse input or a human client's movement integration. In the vanilla run the
fresh sprint punch cleared server sprint, sent target S12 with raw vector
`[0,3686,7200]`, then sent the attacker S1C flags `0x00` and S20 without
the sprint modifier. Sending C0B start again yielded `0x08` and the modifier.
A second equal hit five server ticks later was rejected and emitted neither
clear. The tick and transport order are preserved in local
`out/sprint-wire-current-vanilla/{wire,server}.jsonl`. The experimental
combined profile run uses the same control, with raw Y 3446
(0.43075 blocks/tick versus vanilla 0.46075). A stationary target cannot identify
horizontal retention, and a five-tick rejection cannot distinguish a nine-
from a ten-tick fresh boundary.

The previous human-client captures did not record S1C or S20. The most recent
pair has 2,401 OneClient and 853 Lunar C02 sends, with a clean OneClient footer
and a retained torn Lunar tail. Earlier measured 0.6 movement fits, including
rejections, corroborate client prediction but do not identify when a server
flag was applied. Claude's 2,639 restart candidates and 1,764 hurt-frame cases
remain external counts. Hurt animation alone does not identify authoritative
rejection, and tick-end sprint and C0B cannot resolve within-tick restarts.
The new loopback-only recorder adds timestamped index-0 receipts, own
movement-speed property receipts and tick-start sprint flag, timer and speed.
It shares the passive recorder and leaves the public-server capture path alone.

The Python scheduler and resident native ABI 9 now queue the self flag and
speed updates separately through their normal inbound FIFO. Dirty state is
retained across server handlers until the tracker pass. The receiving state
keeps the watcher flag separate from the local timer, sprint modifier and
previous air acceleration. The new differential regression exercises a clear
before the next rejected attack and a clear delayed until after it. Existing
script, RNG, click-limit and checkpoint schemas are preserved. The reference
still approximates other watcher fields, tracker cadence around equipment
changes and the client frame task boundary. Live client application timing
needs the targeted capture below. S20 delivery to observers other than the
owner is also outside the current scoped tracker model.

Validation passed 292 automated tests, including Python/native packet order,
combat and V2 observations. The pinned-JAR terrain oracle matched all 1,028
clip cases exactly. The historical same-input replay again matched all 3,117
vanilla damage decisions and 891 S12 vectors. The locally recorded experimental
packet matched its own isolated profile. These are server-input and collision
reference comparisons; they do not substitute for the bridge or client
sprint-restart capture.

## Independent matched tests

Frozen A223 and B223 sampled, seed bank 2016870000–2016870017, both seats,
three distance bands and independently crossed kits. Four opponent styles
cover Max, P4, HumanReentryLive and ReentryCycleEarly. Each paired seed used
one of six directed transport conditions, including zero added delay, 40/40
RTT and both roles of 20/100 RTT with two outbound/inbound splits. The
discrete server and client clocks remained independent. There were 1,872
primary bouts and 864 supplementary bouts. The supplementary bouts reused
the same bank and narrowed the rival panel to Max and ReentryCycleEarly.
They are additional controls, rather than more independent seeds.

Score gives timeouts half credit. Intervals are descriptive 95% bootstrap
intervals clustered by scenario seed, in percentage points. Results are matched
to the unmodified policy **within each row's rival subset**.

| Change | CPS cap | Bouts/arm | Baseline W–L–T | Changed W–L–T | Score change |
|---|---:|---:|---:|---:|---:|
| Sprint-jump interception | 6 | 144 | 77–51–16 | 82–50–12 | +2.1 [−3.1, +7.3] |
| Sprint-jump interception | 30 | 144 | 97–44–3 | 103–38–3 | +4.2 [−0.3, +9.0] |
| Remove attack, sneak and sword-use commands at ≥6 blocks | 6 | 216 | 122–78–16 | 129–76–11 | +2.1 [−1.6, +6.0] |
| Remove attack, sneak and sword-use commands at ≥6 blocks | 30 | 216 | 151–62–3 | 151–61–4 | +0.2 [−3.0, +3.2] |
| One attack press, same rolling budget | 6 | 288 | 163–109–16 | 164–109–15 | +0.2 [−2.1, +2.4] |
| One attack press, same rolling budget | 12 | 144 | 80–60–4 | 81–56–7 | +1.7 [−2.1, +5.9] |
| One attack press, same rolling budget | 30 | 288 | 196–89–3 | 202–83–3 | +2.1 [−1.6, +5.9] |

Interception helped most clearly against HumanReentryLive at 30 CPS, +4.9 pp
[+0.7, +9.7]. The overall interval still includes zero. Keep it as a specialist
diagnostic. Long-range filtering dropped issued presses from 5.00 to 3.61 per
20 decisions at 6 CPS and 25.20 to 19.79 at 30 CPS in the matched subset. At
30 CPS its score gain did not replicate. Retain unrestricted actions. The
interventions operate only on client-visible distance, pose and changes
between decisions.

The one-press arm reduced actual 30-cap press frequency from 25.06 to 19.79
per 20 decisions and increased damage per press from 0.095 to 0.126 HP in the
four-rival panel. In the two-rival supplementary arm it retained accepted
critical overrides (89 to 90 at 12 CPS, 103 to 107 at 30 CPS). A crowding
case remains: the 30-cap, zero-delay subset of that smaller panel lost
14.6 pp (24 bouts; 48 bouts in the four-rival panel lost 3.1 pp with a wide
interval). A same-tick repeat benefits from the existing cached pick and can
be processed after intervening events, even when equal damage would ordinarily
be rejected. These results support one press as an efficiency control, with
insufficient evidence to remove multi-press play from training.

Ignoring applied own sprint updates while keeping packets scheduled produced
+2.1 pp at 12 CPS [−2.8, +7.3] and +3.8 pp at 30 CPS [−0.3, +8.3] in the
two-rival control. This ablation affects both seats; it leaves remote tracker
state and link RNG draws intact. It isolates the modeled application effect
rather than emulating the full old scheduler. It demonstrates that correcting
the path can affect competition and should precede sustained training. It does
not determine the magnitude of the live impact.

Reproduce from this worktree without opening the sealed holdout:

```sh
PY=../SwordBot/out/rl-venv/bin/python
MODELS=out/resident-league-review-models/models.json
"$PY" -B -m learning.combat_technique_probe "$MODELS" out/technique-independent-repeat.jsonl --independent --pairs 18
"$PY" -B -m learning.combat_technique_probe "$MODELS" out/technique-timing-repeat.jsonl --timing-control --pairs 18
bash diagnostics/build.sh out/sprint-wire-current-agent.jar
"$PY" -B -m diagnostics.sprint_wire_control out/sprint-wire-vanilla-repeat --agent out/sprint-wire-current-agent.jar
"$PY" -B -m diagnostics.sprint_wire_control out/sprint-wire-hypothesis-repeat --agent out/sprint-wire-current-agent.jar --reported-hypothesis
```

## Manual localhost trials

**First trial: terrain without combat.** With both clients closed, run the
following in the native worktree, then launch both normally and join
`localhost:25565`. Use a new server and keep added transport delay off.

```sh
python3 -B -m diagnostics.click_burst deploy
python3 -B -m diagnostics.terrain_lab layout > out/sprint-validation-bridge.json
bash server.sh --duel-trace --isolated-world
```

With both clients connected, open a second Terminal in the same worktree
and run `python3 -B -m diagnostics.terrain_lab commands`. In the server
console, set both players to Spectator with `gamemode spectator ACCOUNT`
and teleport both using `tp ACCOUNT -442.5 6 -623.5` to load the arena.
Paste the generated terrain commands into the server console. Use
`gamemode survival ACCOUNT` for each and position as follows.

```text
tp iB4NANA_ -442.50 4 -616.50 -90 0
tp SplitSplat72 -442.50 4 -623.50 0 0
```

1. Press **J** in each client to start both recorders. Leave OneClient idle
   and focus Lunar.
2. Hold sneak and W on Lunar for two seconds, then release both. This checks
   the bridge edge clamp.
3. Repeat the Lunar teleport. Hold W without sneak for one second, release,
   and let the fall finish. This checks the first unsupported tick,
   falling motion and void death against the saved geometry.
4. Stop each recorder with **J** before quitting. Type `stop` in the server
   console. Keep both client filenames and the server trace directory
   printed at startup. Review the fall and edge trace before adding combat.

**Next control: one edge hit.** After the movement control is scored, repeat
the same geometry and use the far platform. With empty hands, no armor and no
sprint, put the attacker at `-442.80 4 -610.50 -90 0` and the stationary
target at `-440.48 4 -610.50 90 0`. Start both recorders and punch once
without walking. Leave the target untouched through landing or death. Repeat
after resetting both and saving the first capture. This checks S12 reception,
edge departure and displacement with known input. It keeps the flat-floor
knockback comparison separate from unsupported motion.

**Next flat-floor sprint control.** In a fresh isolated flat world, keep the
target idle in Survival and out of spawn protection. Start both recorders.
Put the attacker at `0.50 4 -2.50 0 0` and the target at
`0.50 4 0.50 180 0`, using empty hands and no armor. Hold W and the sprint
key through a first landed punch and a prompt second click, then release
both. Reset and let hurt resistance expire between repetitions. Record
eight attempts including misses. Repeat with the roles reversed. These
trials align S1C/S20 receipts, local sprint at tick start, the second C02,
S12 and motion. Classify hits by server counters, not by the perceived timing.
If both packets arrive before the same click in every zero-delay case,
repeat this same control at asymmetric delay using the existing managed
proxy. Keep this separate from a conclusion about custom knockback.

For the stationary, approaching/receding and eight-to-eleven-server-tick
knockback controls, follow the
[existing acquisition plan](COMBAT-PHYSICS-DIAGNOSTICS.md#localhost-acquisition-plan).
Run vanilla first and vary one experimental knob per comparison. The reported
profile remains an isolated sensitivity test. It does not represent verified
public-server behavior.

## Prepared 120M decisions per lineage

The new runner reads A223/B223 directly from the completed iteration-1221
resident cut and checks the source log, lineage seeds and counters. Both
critics, all actor and optimizer tensors, lineage RNG and curriculum fields
are restored. Historical snapshots from both previous runs remain available,
and the starting A223/B223 actors also become immutable archive entries and
direct evaluation opponents. Output is new. The preceding run did not
serialize resident arena internals, so arena clocks, current fights and
rotation state start fresh with an independent seed. No sealed bank is used.
The continuation retains the existing opponent shares: 55% self/peer, 20%
archive, 5% re-entry specialists, 10% other scripts and 10% close rehearsal
(including Max, Fixed and peer). Both participants receive independent CPS
assignments with 50% at 30, 30% at 12–29 and 20% at 4–11. Neither the
interception nor the action filtering is applied to learned actors. Rules
remain vanilla and all validated actions are available.

Preflight restored source counters A 222,891,077 and B 222,888,579. The
disposable 4-arena smoke ran 12 then 8 learner decisions per lineage,
including the short fragment's shared-buffer slice and an actual PPO update.
Maximum rollout-to-learner log-probability error was 2.39e−6. At the previous
52.17k combined learner decisions/s wall rate, 240M combined decisions would
take about 77 minutes. This is a projection. The 90-minute cap stops at a
safe boundary even if the decision budget remains. At width 1,536 the full
budget is 2,441 fragments of length 32 and one of length 13. A separate three-update benchmark
at six shards, width 1,536 and length 32 measured 64.8–68.1k server ticks/s
including PPO (median 66.0k versus the previous 67.1k short benchmark).
Median collection was 0.327 s and PPO was 0.431 s. The small sample does not
establish a throughput change. The substantial run has not been started.

Run from the native worktree. The first invocation prints the resolved plan
without starting training. The second runs the standalone job.

```sh
PY=../SwordBot/out/rl-venv/bin/python
RUN=out/resident-league-120m
LIB=out/wave-sprint-metadata.so
"$PY" -B -c 'from physics.native_event_wave import build; build("out/wave-sprint-metadata.so")'
args=(out/sustained-v2-native-overnight-20261230-b "$RUN"
      --resident-source out/resident-league-next --library "$LIB"
      --decisions 120000000 --seconds 5400 --seed 8841097 --eval-seed 2017230000)
"$PY" -B -m learning.resident_league_v2 "${args[@]}"
nohup "$PY" -B -m learning.resident_league_v2 "${args[@]}" --execute > "${RUN}.log" 2>&1 </dev/null &
```

```sh
# Monitor progress, checkpoints and evaluation.
tail -n 12 out/resident-league-120m/progress.jsonl
ls -lt out/resident-league-120m/archive | head
python3 -c 'import json,sys; rows=list(map(json.loads,open(sys.argv[1]))); [print({k:v for k,v in r.items() if k!="rows"}) for r in rows[-12:]]' out/resident-league-120m/evaluation.jsonl
# Graceful stop and check for the final status afterward.
touch out/resident-league-120m/STOP
tail -n 1 out/resident-league-120m/progress.jsonl
```
