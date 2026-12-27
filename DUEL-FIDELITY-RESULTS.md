# Simulator client fidelity audit

Baseline `2cc959a` on `phase/simulator-benchmark`. The scheduled default now uses the mapped-client behavior below. `Duel.step` remains the historical immediate-delivery mechanics interface. The replay and benchmark accept `--client-model legacy` to reproduce the previous scheduled client. Both models use the same server damage, knockback, and movement calculations.

## Attack prediction and input order

| Phase | Evidence and simulator behavior |
| --- | --- |
| Early client input | Mapped `Minecraft.runTick` picks with partial ticks 1, before controller synchronization and before mouse/keyboard polling and hotbar handling. Forge START precedes the pick. `EntityLivingBase.getLook` reads head yaw and current pitch. `EntityPlayer.updateEntityActionState` updates head yaw from body yaw later. The simulated absolute aim is applied before the pick, and a same-tick body turn changes pitch immediately but still uses the previous head yaw for the pick. One cached target serves the drained attack presses. |
| Item use and click dispatch | The active-item branch drains clicks even if a release occurs or the hotbar changes that tick. The mapped model keeps that gate and clears a switched sword's active use during living update, without inventing a C07 for a slot change while holding use. On a release, the controller syncs the selected slot before C07. A click calls `EntityPlayerSP.swingItem` and sends C0A first, including a miss. Entity clicks then sync the slot if needed (C09), send C02, and call the local attack. A suppressed click sends neither swing nor attack. |
| Local attack | `EntityOtherPlayerMP.attackEntityFrom` returns true, including when its hurt-resistance field is populated. The unenchanted local sprint hit therefore multiplies attacker X/Z by 0.6 and clears sprint before movement. Y, target HP, and the server remain unaffected by this client-side computation. The remote entity also receives a local motion impulse in Java. The scoped observation uses its tracker-interpolated position, which does not integrate that motion. The simulator leaves remote animation effects from that impulse out of scope. |
| Local movement and report | `EntityPlayerSP.setSprinting(false)` resets the sprint countdown. Movement can immediately restart sprint with forward and the dedicated sprint key held. The walking report compares the final bit with the previous sent bit, so a clear-and-restart during the same client tick can yield no C0B. An airborne player still uses the previous tick's air acceleration factor. |
| Server attack | C02 is processed independently using server positions, effective item attribute, sprint state, and resistance. A rejected attempt leaves server sprint and motion in place. An accepted sprint hit or sprint override clears server sprint and scales attacker X/Z by 0.6. A later C0B can change it again. No rejection packet reverses local prediction. |

**Controlled mapped JVM evidence.** The fixture calls the real local `PlayerControllerMP.attackEntity`, `EntityPlayerSP.swingItem`, and `EntityOtherPlayerMP.attackEntityFrom` on a stub world and records packets at the queue call. For both resistance 0 and 19, sprinting local motion `(.2,.03,.4)` became `(.12,.03,.24)` and the countdown became 0. Remote HP stayed 20. Its local Y/Z motion gained `.1/.5` at yaw 0. Without sprint, both resistance cases left velocity and health unchanged. C02 was queued while the sprinting attacker's Z motion was still .4 and sprint was still true. The fixture verifies this path without a server round trip. The Python tests also queue a local sprint attack against a server target that rejects it, and verify burst presses, C0B behavior, hotbar/item use, and pre-turn head yaw.

**Existing live evidence.** First-session server ticks 15700 and 23688 were two accepted sprint attacks. Both clear server sprint at the attack handler. Attacker Lunar END sprint was true → true for 15700, with forward and sprint held, and true → false for 23688, where forward was released. Using the actual preceding attacker snapshot and sampled keys, the isolated next-tick motion errors are:

| Server attack | Local END interval | Previous model → local prediction (blocks/tick) |
| --- | --- | --- |
| 15700 | 2799 → 2800 | .0331616 → .00001684 |
| 23688 | 10788 → 10789 | .0280146 → .00000604 |

The tap and END samples cannot directly show a within-tick sprint change. The scoped prediction agrees with both observed displacements. The follow-up's rejected equal hit (4699, resistance 17) was stationary. The recordings therefore do not yet show a *rejected sprint* hit from both perspectives. The JVM and deterministic simulator tests establish the scoped distinction without claiming that live case.

**Remaining input limits.** Controller input still supplies action intents rather than physical event ordering. Render-loop mouse sampling, GUI/focus gates, hotbar IDs for two slots with identical weapons, native double-tap sprint, hold/repeat timing for right click and use duration remain approximations. The C0A queue is modeled, while server S0B animation broadcast and arm animation phase are excluded. Output rotation may differ when replay uses END body yaw as an input proxy. Recorded poses after initialization serve as comparison targets.

## Opponent observation audit

Mapped `EntityTracker.trackEntity` registers multiplayer players with a two-tick update interval. `EntityTrackerEntry.updatePlayerList` can run its pose work off cadence when airborne bookkeeping or a dirty watcher forces it. `isAirBorne` is separate from ground contact. The tracker emits S14 relative movement/look or S18 absolute pose. It floors coordinates at 32 units per block and angles at 256 units per revolution. The change threshold is four units on any relevant axis. Relative offsets use signed bytes. Ground transitions and offsets outside the signed range force the absolute path on a tracker update. There is also a position refresh every 60 tracker ticks and a forced-absolute threshold after 400 eligible pose checks. S19 head look is transmitted separately from body look. S1C metadata, S04 equipment and S19 hurt status are independent of the pose stream.

The previous simulator copied exact server coordinates and body angles whenever they changed at a server boundary, and copied the server hurt counter along with them. The scheduled default now sends separate quantized pose and head updates, uses client-delivered status for remote hurt time, and advances the remote player across three local ticks after receiving a pose. A relative look-only update uses the receiver's last decoded coordinates, while movement without look uses its current angles. Ground flags apply on delivery. Blocking is applied after the remote update from a delivered use flag. Weapon visibility updates from the equipment processed by the living step. The local JVM fixture observes a signed `−5` relative update with signed look followed by an absolute update on the next airborne ground transition, and checks three interpolation ticks across the yaw wrap. Python tests compare the same outputs.

Still missing are tracker link/unlink and chunk visibility, actual tracker age at capture anchors, delayed render partial ticks, exact S1C/S04 dirty-packet boundaries and ordering, remote arm animation, and UI/world effects. The model uses live combat on already tracked standing targets. Sprint/use/equipment fields share an approximate tracker flags update. A same-tick flip restored before the next tracker sample can miss an intermediate dirty event. No simulated controller reads authoritative server position, health or resistance through `Observation`.

## Replay rerun

All 11 original windows and 17 follow-up windows were rerun with the same anchors and nominal clocks. This tests integrated predictions against recorded client and server snapshots. The raw-edge pass remains separate from the wire-derived action proxy. These are RMS errors across scored players. Values compare **legacy → mapped**.

| Dataset and action inputs | Client position RMS (blocks) | Opponent position / yaw RMS (blocks / °) | Client / server health RMS (HP) | Ordered combined handlers | Ordered attacks / S12 |
| --- | --- | --- | --- | --- | --- |
| First, key and wire | .0621 → .0548 | .245 / 1.37 → .0904 / .380 | .621 / .612 → .621 / .612 | 410/528 → 410/528 | 18 / 12 → 18 / 12 |
| Follow-up, key and wire | .103 → .103 | .170 / 1.75 → .101 / 1.33 | .867 / .912 → .614 / .691 | 569/814 → 569/814 | 40 / 26 → 41 / 26 |
| Follow-up, raw edges | .103 → .103 | .170 / 1.75 → .101 / 1.33 | .733 / .770 → .401 / .489 | 569/814 → 569/814 | 40 / 26 → 41 / 26 |

The follow-up's extra ordered-attack mismatch and reduced health error are both in override 5 (anchor 5321). Aligned hit timing differs from the capture despite closer health. The correction does not resolve handler queue and C03 batching errors. The S12-only movement validation still matches all grounded flags over 377 ticks. Same-input checks over the paired windows still match all 39 damage acceptances and 24 exact player S12s. The largest same-input movement error in the windows remains below `4e-16` blocks/tick. A trajectory fit alone cannot establish which tracker packet led to a particular rendered pose. No live capture in this work used the new tracker hooks.

## Slot bias and cost

The fixed-clock diagnostic retains its stable client-ID order on ties. The benchmark's `--mirrored-phases` mode gives the two logical players different seeded client phases and swaps the complete setup, phase, link profile, clock/jitter stream, and exact-tie priority between slots. The server clock is held fixed across each pair. Timing can still cause a win. A simultaneous lethal two-click regression changes winner when tie priority is reversed. Mirrored evaluation measures whether the associated result follows its configuration after swapping slots.

320 matches per row, seed 19, 360 tick cap on the connected Apple M4. Fixed-mode speeds are medians of two single-worker runs. Mirrored-mode speeds are single runs. Direct mode remains a historical mechanics diagnostic.

| Scheduled mode | Client model | Slot A / B wins / draws | Same-level A / B / draws | Swapped-pair disagreements | Duel steps/s |
| --- | --- | --- | --- | ---: | ---: |
| Causal, fixed | Legacy | 167 / 122 / 31 | 68 / 32 / 28 | 48/160 | 7,085 |
| Causal, fixed | Mapped | 186 / 127 / 7 | 81 / 40 / 7 | 43/160 | 6,145 |
| Causal, mirrored | Mapped | 156 / 156 / 8 | 60 / 60 / 8 | 0/160 | 6,224 |
| Latency, fixed | Legacy | 149 / 153 / 18 | 50 / 60 / 18 | 42/160 | 6,417 |
| Latency, fixed | Mapped | 142 / 162 / 16 | 48 / 64 / 16 | 37/160 | 5,807 |
| Latency, mirrored | Mapped | 154 / 154 / 12 | 58 / 58 / 12 | 0/160 | 5,852 |

The mapped default costs about 13% on the causal benchmark and 10% on the latency benchmark, comparing fixed-mode medians within this run. These workloads generate different actions and trajectories. Summed worker peak RSS for these one-worker runs stayed near 25 MiB. The fixed-clock advantage remains substantial, including in same-level duels. Mirroring is the evaluation protocol and leaves each duel's actual arrival ordering intact.

## Reproduce

Use the existing authorized MCP stable 22 Minecraft 1.8.9 runtime classpath from the local Forge/Loom build. Include its mapped Minecraft and Forge JARs and resolved runtime dependencies. The shell script compiles the original fixture in a temporary directory. The repository contains no copied Minecraft implementation or runtime files.

```sh
bash tests/reference/run-client-fidelity.sh "$MINECRAFT_189_CLASSPATH"
bash test.sh
python3 -B -m physics.fidelity_check recordings/duel.wz4A5P1Z recordings/duel.YPgQMlFD
python3 -B -m physics.validate_movement --floor-height 4 recordings/*.jsonl
python3 -B -m physics.benchmark --mode causal --client-model legacy --episodes 320 --repeat 2
python3 -B -m physics.benchmark --mode causal --client-model mapped --episodes 320 --repeat 2
python3 -B -m physics.benchmark --mode causal --mirrored-phases --episodes 320
```

Repeat the benchmark with `--mode latency` for the other three rows. The manual capture below would resolve timing gaps left by the current data.

## Live follow-up, trial 1

Lunar attacked OneClient with toggle sprint enabled. The three complete streams are preserved locally under `recordings/duel.ahWJi0DL/`. All passed schema, sequence, monotonic elapsed clock, and clean-stop checks. Lunar (entity 0) recorded 46 attack-down edges, 46 C0A swings, and 46 C02 sends to entity 1. Every send paired in order with a server attack and damage handler. Each C0A preceded its C02. The capture independently logged S14/S18/S19 on both clients (146/51/2 on Lunar and 241/7/8 on OneClient). It did not isolate the tracker timing cases.

| Classification | Server tick or first → second tick |
| --- | --- |
| Opening iron-sword hit | 1337, 7 HP, fresh S12 |
| Punch → rejected sprint punch, live target | 1570→1577, 1628→1633, 1984→1988, 2016→2021, 2042→2047, 2068→2072, 2090→2096, 2113→2117, 2137→2142, 2161→2165, 2222→2227, 2474→2479, 2493→2498, 2512→2517, 2540→2545, 2558→2563, 2582→2586, 2600→2604 |
| Isolated fresh sprint punch | 2187, 1 HP, fresh S12, server clears sprint and Lunar ends tick sprinting |
| Lethal punch → rejected sprint punch, zero-health target | 2245→2250. Preserve the rejection separately from living-target resistance. |
| Punch → rejected sprint attack with iron sword selected | 2874→2878. C09 and C02 were processed in the same tick before the attacker's next living update. Effective incoming damage was still 1 HP. |
| Punch → accepted sprint iron-sword override | 2915→2920 and 2949→2954. Slot handler ran the preceding tick. Incoming damage was 7 HP, prior damage 1, and only the 6 HP difference applied, capped by remaining health. Server cleared sprint and no S12 was sent. The second override was lethal. |

The 19 living-target rejections had pre-hit resistance 13–16, unchanged health and server sprint at attack-handler exit, and no S12. In 16 cases Lunar END sprint remained true with forward and the sampled sprint binding held, and no C0B was sent in the attack tick. In ticks 2563, 2604 and 2878 the sampled forward binding was released, Lunar END sprint was false and C0B STOP followed C02. The server trace places each STOP after the rejected attack handler in the same tick. Tick END and packet samples do not directly expose the intermediate local sprint bit or physical sprint-key state under toggle sprint.

Using the preceding client END state and the sampled attack-tick controls, the isolated next-tick motion prediction error across the 19 rejections was 0.01519–0.03184 blocks/tick with legacy movement and 0.00000376–0.0000959 with attack prediction. Together with the mapped fixture, this supports local attack slowdown and same-tick sprint restart independently of server damage acceptance. The diagnostic uses recorded pre-hit state per isolated comparison and does not measure free-running trajectory accuracy.

Raw SHA-256 digests:

- Lunar `a5fb5f0ba627f98c636ed8ade1f3060286ae7b5b116b3d9355997df2229cfc92`
- OneClient `a682a28feaf56f0813f288ac5fb9f0a057e1cd5cf0f33a19e3717847d408fb37`
- Server `cbc86f1fe97f7f38cc5dbddd1886c8287a7e322f3d91fba58815ebbdc6e4827f`

## Live follow-up, trial 2

Both client traces and the authoritative server trace passed schema, sequence, monotonic clock and normal-close checks. The labeled raw directory is `recordings/duel.ooCy7Gxy/`. It contains the whole session, including two unexpected accepted OneClient-to-Lunar attacks at server ticks 1787 and 1845. Each attack and S12 preceded both movement handlers in its server tick. Lunar moved from knockback in those intervals, so the full receipt analysis retains both. The three continuous free-running windows exclude the attacks and separate repositioning. OneClient had three recorded attack-down edges, six C0As and two C02s. Both C02s followed a C0A. One held-input interval produced four C0As without a C02. This capture does not resolve the reason for those swings or validate borderline cached picks.

### Tracker generation, timing and application

- Lunar received 377 S14, 25 S18 and 59 S19 head packets for OneClient. OneClient received 85 S14 and 10 S18 for Lunar. The closest server END was within 1 ms of 99% of the pose taps in each stream. This is same-host wall-time correspondence, with millisecond precision and no server-side tracker send timestamp. It does not measure one-way transport. The tap-to-next-START medians were 17.53 ms and 15.18 ms, respectively, with p95 of 51.11 and 37.45 ms. START is an application boundary proxy. Receipt timestamps are from Netty.
- On Lunar, 221 consecutive pose intervals were two server ticks and 18 were one tick. There were longer gaps during smaller changes and pauses. All 61 zero-displacement, no-look refreshes shared server tick phase 39 mod 60. OneClient's 75 refreshes shared phase 8 mod 60. This agrees with separate tracker ages, the two-tick cadence and the 60-tick refresh. A dirty update can run off cadence. The traces did not record the server dirty flags, so individual off-cadence causes remain unresolved.
- The decoded movement and absolute endpoints matched the closest server END's coordinate floors on 256/258 Lunar packets and 20/20 OneClient packets. Across Lunar's matching endpoints, the 1/32-block coordinate floor introduced .0301 blocks RMS, .0406 p95 and .0483 maximum. Two grounded Lunar receipts at server ticks 4779 and 4899 decoded to Y 3.90625 over a server floor at Y 4. The mapped tracker and new regression reproduce this case. A landing S18 resets the receiver's base even when movement was below the four-unit threshold for refreshing the sender's base. A later S14 refresh sends the signed −3 Y delta relative to that older sender base. No client floor clamp should erase this.
- OneClient jumped 11 times at END ticks 4035, 4087, 4137, 4190, 4255, 4308, 4320, 4375, 4407, 4439 and 4475. Ten takeoff and ten landing transitions appeared in Lunar's stream, all S18. The landing at 4319 lasted one local tick before another jump, and Lunar did not receive an intervening grounded pose. OneClient also saw four S18 ground changes from the two Lunar knockbacks. Packet-derived ground matched every scored client END. Ground applies immediately with the packet, before the three-tick position interpolation completes.
- S19 head yaw matched every scored tick on both receivers. Lunar body yaw and pitch differed from the mapped replay by .570° and .720° RMS, with maxima of 3.75° and 10°. The mapped JVM now exercises the actual S14 handler and confirms that position-only packets restart interpolation with the current angles, interrupting an unfinished turn. At Lunar END 587, a position-only S14 instead continued toward the preceding S18 look target. Keeping the last wire look target on such packets reduced Lunar body yaw RMS to .000000284° and pitch RMS to .000000036°. OneClient's remote angles matched the mapped model throughout its observed range, but it did not see a comparable rapid rotation sequence. The Lunar result is profile-specific evidence. The default keeps mapped behavior.

### Position errors and combat relevance

Receipt replay starts from one settled client pose, applies the intercepted packets in FIFO at the next recorded START, and advances interpolation once per local tick. It does not substitute recorded poses during replay. The one-tick-late pass moves the same receipt stream one client tick later. The server snapshot comparison uses the last captured END at or before each client END on the common host clock. Rows below give median, RMS, p95, p99 and maximum in blocks, with empirical nearest-rank percentiles.

| Predicted reference against observed opponent | Samples | Median | RMS | p95 | p99 | Max |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Lunar, receipt replay | 4,679 | 0 | .00000123 | .00000351 | .00000527 | .00000690 |
| OneClient, receipt replay | 4,634 | 0 | .00000028 | 0 | 0 | .00000629 |
| Lunar, receipts one tick late | 4,679 | 0 | .0628 | .2037 | .2511 | .2875 |
| Lunar, newest wire position without interpolation | 4,679 | 0 | .0960 | .2260 | .4421 | .5750 |
| Lunar, latest authoritative server pose | 4,679 | .0375 | .1283 | .3952 | .5122 | .5748 |
| First duel capture, legacy free replay | 1,056 | .0376 | .2448 | .5622 | .8602 | 1.4834 |
| First duel capture, mapped free replay | 1,056 | 0 | .0904 | .2275 | .3361 | .5376 |
| Timing follow-up, legacy free replay (input edges) | 1,496 | .0391 | .1695 | .4344 | .6075 | .7862 |
| Timing follow-up, mapped free replay (input edges) | 1,496 | 0 | .1007 | .2507 | .3953 | .5514 |
| Trial 2, legacy free replay (both receivers) | 2,046 | .00817 | .7703 | 2.0992 | 2.4876 | 2.7262 |
| Trial 2, mapped free replay (both receivers) | 2,046 | 0 | .7545 | 2.0506 | 2.5361 | 2.7643 |

For the two historical mapped runs, horizontal/vertical RMS was .0758/.0494 and .0977/.0244; radial/lateral horizontal RMS relative to the observer was .0749/.0116 and .0969/.0122. The remaining error was mostly in separation rather than sideways aim. The Lunar receipt replay residual is consistent with the recorder's five-decimal rounding. Even restricted to 645 moving or airborne samples, receipt-driven RMS was .00000331 blocks. Over those same samples, a one-tick delay gave .169 blocks RMS and the last server END differed from the actual client view by .330 blocks RMS. The client genuinely saw lagged and quantized positions. The historical free-running residual therefore cannot be interpreted as a decoder error or removed by replacing the client view with authoritative state.

The long Trial 2 movement window contains five sprint starts with the sampled sprint binding false. In that 475-tick window, an isolated movement replay from one anchor drifted to 1.57 blocks RMS with sampled bindings. Giving only the five observed C0B START ticks an inferred sprint intent reduced it to .00000647 blocks RMS. This identifies a large action reconstruction error, without establishing whether toggle sprint, vanilla double-tap, or input sampling produced the missing intent. The C0B-assisted run is diagnostic. The free simulator still generates its own C0B and receives no future pose corrections.

The targeting probe holds each recorded END observer position, head yaw and pitch fixed and substitutes only the opponent pose. The reach subset places the real ray-box intercept within .15 blocks of 3.0; the hitbox subset checks whether expanding versus contracting the real box by .10 blocks changes the reach-limited result. These are END-derived pick decisions, not observed click outcomes, and the subsets overlap.

| Comparison | Changed picks, all | Near reach | Near hitbox |
| --- | ---: | ---: | ---: |
| Trial 2 Lunar, receipt replay | 0/4,679 | 0/5 | 0/392 |
| Trial 2 Lunar, one tick late | 19/4,679 | 3/5 | 15/392 |
| Trial 2 Lunar, latest server END | 40/4,679 | 2/5 | 16/392 |
| First duel capture, legacy → mapped | 17→6/1,056 | 7→3/21 | 8→4/54 |
| Timing follow-up, legacy → mapped | 17→5/1,496 | 6→4/210 | 8→3/229 |
| Trial 2, legacy → mapped free replay | 65→62/2,046 | 1→1/4 | 14→15/107 |

### Scheduling and readiness

Outbound C03 matched the server handler stream by payload and FIFO. Over Lunar's paired span, the server handled zero/one/two reports on 285/4,110/285 ticks. OneClient's distribution was 305/4,025/305. Median tap-to-handler was 18 ms for Lunar versus 34 ms for OneClient. These differences combine generation phase, transport and handler queueing. Fixed nominal clocks disagreed with Trial 2's per-tick combined handler order on 1,022 of 1,023 replay ticks. The earlier fight windows remain at 410/528 and 569/814 combined handler mismatches, but ordered attack mismatches are 18/528 and 41/814. Same-input checks still match all 39 damage handlers and 24 player S12 events, and all 377 passive knockback movement ticks retain matching grounded flags. High handler mismatch counts include movement-only reordering. The boundary probe and the earlier health divergence establish that timing can affect combat despite exact same-input damage.

The simulator's runtime defaults are unchanged. The regression suite passed 97 Python tests plus the Java bot and recorder tests, and the mapped JVM reproduced both the no-look interruption and the landing offset. The 320-duel mirrored latency benchmark retained digest `3819599f`, 154/154 wins, 12 timeouts and 0/160 mirrored disagreements. It ran at 5,780–5,806 steps/s versus the previous 5,852 steps/s sample, with no new runtime execution path.

The next focused milestone is a targeting capture near the reach sphere and a lateral hitbox edge, with a deliberate turn then click, a clear miss, and consistent flat-ground gear. The useful missing evidence is the target actually picked at click dispatch and its ordering relative to C0A and C02. The tracking evidence supports an initial flat-ground Python proof of learning once that targeting check is complete and training is separately authorized. The current data do not justify blocking that initial experiment on injected latency. A directed one-way delay experiment is needed before claiming latency robustness or transferring spacing behavior. The fixed-clock validation residuals should stay visible in evaluation.

### Raw SHA-256 digests

- Lunar `90f931f6d866665e9a4c15053100ebdda85329167c111e40a518c92a716685df`
- OneClient `2f138bd18dca029df5e14bddbdb55ead2b5519242283e85f4c63b5fb86f7a7a8`
- Server `e0b8e666f96c5f6433c9254c4e15950ccdae6f9d9dae599c722c8cfa9a5a4f79`

### Reproduce trial 2

```sh
python3 -B -m physics.observation_validation recordings/duel.ooCy7Gxy --windows tracker
python3 -B -m physics.observation_validation recordings/duel.wz4A5P1Z --windows first
python3 -B -m physics.observation_validation recordings/duel.YPgQMlFD --windows followup
```

### Localhost follow-up protocol

Use only the rebuilt passive `out/recorder-only.jar` in the two clients. Start `bash server.sh --duel-trace` and join literally `localhost`. Use the flat floor, no armor and no regeneration, with both clients recording via J. Stop and save both before stopping the server. Keep the three local files and label the attempts with notes.

1. **Sprint clear versus restart.** At a safe distance, start sprinting straight toward the stationary partner and land one bare-hand hit with forward and sprint held through the click. Reset after health and resistance settle. Repeat but release forward at the click and leave sprint held. Compare attacker C0A, C02, C0B, displacement, and server pre/post sprint. This distinguishes immediate restart from a stop visible on the wire.
2. **Rejected sprint attack.** Use a stationary lit target and a close start. Land an initial walking punch, follow the target, then sprint and attempt a second bare-hand click before ten server ticks have elapsed. Repeat a few short attempts and wait at least two seconds between trials. Retain a trial only as the claimed rejection case if the server logged C02 with sprint true and rejected equal damage above resistance 10. Preserve misses and other trials as separate evidence. This tests whether the locally predicted slowdown persists when the server explicitly rejects the C02.
3. **Pose, head yaw and arrival.** Keep the observer stationary facing the partner. The partner walks straight, stops, makes one small turn and then one clear quarter-turn, jumps once and lands. Leave two seconds of idle time between actions. Repeat with the views swapped. Compare the observer's signed `track_relative`, `track_absolute` and `track_head` rows with client START/END pose and the server trace. This tests on-ground transitions, threshold and head/body timing, and whether pose interpolation was restarted by packets arriving before a client tick. Recorder hooks have build coverage. Their behavior on both live profiles is pending.

## Live turn-and-click validation, trial 1

The full session is preserved under `recordings/duel.YhZNAdBO/`. Both schema 2 client traces ended manually and the schema 1 server trace ended with shutdown. All three parse with contiguous sequences, monotonic elapsed time and no capture errors. The SHA-256 hashes in Lunar, OneClient and server order are `8b0f8777e03af9264f14a8baa87f20c6a41016f56a730e0b3deb1ad4d48453b3`, `19f79e234c8197637e433c3f9755bf660839ac139be2f394442a1df3114ed910` and `648d07d578fd803cdcacab8ef5220f2a2be6ea8a78abfbe1ee66268604755357`. Lunar was ID 1 and clicked OneClient, ID 0. Both clients captured aim at START. Only Lunar attacked, so the OneClient attack-down cache path was unexercised.

All 21 attack presses were in distinct client ticks and each preceded one C0A within the same START/END pair. The 19 cached ENTITY picks also produced C02s, each after the swing. Both cached MISSes swung without C02. Target IDs and the enclosing FIFO movement/attack stream match the server. All 19 handlers applied one point of damage and emitted one S12. Resistance was zero before each. OneClient received all 19 velocity vectors verbatim and the health sequence 19 through 1. C02 tap to handler wall time was 19–28 ms (median 23), including queueing. Seventeen attack handlers preceded both movement handlers in their server tick and two fell between them. The mapped damage/knockback diagnostic reproduced all 19 outcomes and wire vectors exactly.

The aim age is the time from the first START sample showing the latest body-yaw or pitch change above 0.01° to the attack-down callback. It measures sampling age, not physical mouse-to-click latency. The first 13 attempts used the same two-block marks. For attempts 14–21, Lunar translated 1.93–2.19 blocks between clicks to follow the target, although both poses were settled for the five preceding client ticks and at the click. Keep them as repositioned controls, outside the fixed-position comparison.

| # | Lunar tick | Aim age (ms) | Body / head yaw (°) | Pitch (°) | Classification | Cached pick / server tick |
| ---: | ---: | ---: | ---: | ---: | --- | --- |
| 1 | 582 | 3900 | −1.04 / −1.04 | 14.44 | Settled baseline | Hit / 789 |
| 2 | 807 | 1448 | −22.79 / −22.79 | 1.74 | Settled off target | Miss |
| 3 | 2474 | <1 | −4.18 / −6.26 | 2.78 | Turn and click, same sampled tick | Hit / 2681 |
| 4 | 2952 | <1 | 7.83 / 18.10 | 0.35 | Same tick, head ray misses | Hit / 3159 |
| 5 | 3158 | <1 | −0.17 / −5.74 | 8.70 | Same tick | Hit / 3365 |
| 6 | 3315 | <1 | −4.70 / 20.53 | 10.27 | Same tick, head ray misses | Hit / 3522 |
| 7 | 3424 | <1 | −6.96 / −17.92 | 9.05 | Same tick, head ray misses | Hit / 3631 |
| 8 | 3509 | 47 | 26.45 / 26.45 | 11.31 | Turn on prior tick, still off target | Miss |
| 9 | 3540 | <1 | 9.05 / 15.49 | 10.61 | Same tick, head ray misses | Hit / 3747 |
| 10 | 3623 | <1 | 1.04 / 0.52 | 10.27 | Same tick, small finishing turn | Hit / 3830 |
| 11 | 3688 | <1 | −12.70 / −11.66 | 8.18 | Same tick, 0.038 block from lateral edge | Hit / 3895 |
| 12 | 4756 | 1051 | −0.17 / −0.17 | 11.48 | Settled delayed control | Hit / 4963 |
| 13 | 4950 | <1 | −9.05 / 10.79 | 12.18 | Same tick | Hit / 5157 |
| 14 | 5042 | 952 | 0.52 / 0.52 | 9.22 | Repositioned | Hit / 5249 |
| 15 | 5161 | 898 | −2.09 / −2.09 | 9.92 | Repositioned | Hit / 5368 |
| 16 | 5228 | 699 | −6.79 / −6.79 | 13.40 | Repositioned | Hit / 5435 |
| 17 | 5294 | 50 | 1.91 / 1.91 | 14.27 | Repositioned, turn on prior tick | Hit / 5501 |
| 18 | 5356 | 800 | 4.70 / 4.70 | 12.01 | Repositioned | Hit / 5563 |
| 19 | 5409 | 500 | −0.52 / −0.52 | 15.66 | Repositioned | Hit / 5616 |
| 20 | 5465 | 451 | 8.53 / 8.53 | 13.05 | Repositioned | Hit / 5672 |
| 21 | 5520 | 297 | −6.26 / −6.26 | 20.18 | Repositioned | Hit / 5727 |

### What the targeting comparison establishes

- At every press, START and callback eye, angles and target box agreed. With these same inputs, the mapped head-yaw ray agrees with 17/21 cached pick kinds. Using current body yaw agrees with 21/21 with the same geometry and pitch. The four disagreements (4, 6, 7, 9) all occurred at fixed positions during a turn, with the server still holding the previous body yaw. The capture shows that Lunar used a body-aligned ray in these attempts. The standalone mapped `EntityPlayerSP.getLook(1.0f)` check with distinct yaws confirms head yaw in the authorized reference.
- For ENTITY picks, substituting body yaw into the mapped 65,536-entry direction table leaves up to .003049 block of intercept error. A diagnostic alternative using a 4,096-entry sine table reduces all 19 intercept errors below 4e−8 blocks. This is evidence for a fast-math-style ray in this Lunar configuration. It does not identify the responsible client code or setting. Reproduce it with the sampled eye and recorded AABB expanded by Java float 0.1, the same float32 yaw and pitch arguments as `physics.targeting.look_vector`, and sine/cosine lookup indices truncated toward zero after float32 scaling by `4096/(2π)`, adding 1024 before truncation for cosine. Intersect the resulting 4.5-block segment with the box. The 4,096-entry model is a same-input diagnostic, not a simulator setting or an input to prediction.
- The cached hit distances were 1.137–1.657 blocks. Attempt 11 gives one lateral-edge hit, with the cached intercept .038 block inside the expanded X face. There is no reach-boundary bracket. The newest server END before each click gave the same 21 pick kinds as the corresponding visible box when using the same body ray. At the 19 handler landmarks the visible target center and authoritative center differed by at most .02925 block. This stationary-at-click dataset does not exercise a delayed view changing a decision.
- This capture shows a Lunar-to-mapped targeting difference. It leaves exact internal cache refresh timing, reproducibility on OneClient, a centered hit after a one-tick turn, multiple attack downs in one tick, and server rejection within this targeting experiment open. Keep the mapped default. Use the fixed-boundary and moved-target follow-ups before deciding whether an explicit client profile is useful and before making the final proof-of-learning readiness assessment.

Reproduce packet alignment and authoritative comparisons locally:

```sh
p=recordings/duel.YhZNAdBO
python3 -B -m physics.validate_duel "$p/server.jsonl" "$p/lunar-main.jsonl" "$p/oneclient-alt.jsonl" --timing
bash tests/reference/run-client-fidelity.sh "$MINECRAFT_189_CLASSPATH"
```

### Audit of the four disputed Lunar flicks

Lunar START, attack-down, C0A, C02 and END are in sequence within the same tick for each disputed click. Attack-down occurred .158–.208 ms after START, and END was still .269–.405 ms after attack-down. The sampled eye, target box and angles agreed at START and attack-down. Both mapped and body-yaw rays miss from the preceding two START samples. At END the head updates to the current body angle, which is too late to explain the earlier wire attack. A callback aimed with the wrong client tick, or a cache carrying forward one of the preceding sampled rays, would therefore give the wrong result. The earlier recorder read the cache and angles and did not call the picker, consume an attack press or alter packet delivery. The matching authoritative handlers establish that the attacks occurred independently of the diagnostic cache reading. The traces do not identify the exact render or tick call that populated Lunar's cache.

The headless installed mapped 1.8.9 reference now calls the actual `EntityRenderer.getMouseOver` on a clear-line-of-sight stub world at the four recorded angle triples and equivalent two-block pose. All four miss with the recorded head angle. Substituting the recorded body angle for head yaw yields four entity picks. It also exercises reach at 3.39/3.41 blocks center-to-center, lateral offsets .39/.41 blocks at two blocks distance, and the actual `Minecraft.clickMouse` dispatch. Two presses using a cached entity produce C0A, C02, C0A, C02 even if the view changes before dispatch. Two dispatch calls after a miss produce one C0A and no C02 because the first sets the miss counter. This is a mapped fixture with a stub world and packet sink. Device queues, live client timing, and official-launcher execution are outside its coverage.

## Live turn-and-click validation, trial 2

The complete role-reversed capture is preserved in `recordings/duel.KcuSDoPj/`. Lunar (ID 1), OneClient (ID 0), and the server passed the clean-close, sequence, elapsed-clock and schema checks. SHA-256 digests in that order are `adf7e28227af5b203e7b49ae63e9fd93e98d7a4be6089149854e3b5ebc8f6a33`, `cc1b075d7cccd3b74e1eeb47942ffca1e0553edd89ae4c6f1a3db51f28dfbcee`, and `3d3e757223737156d90f2c8e0c4d1f8c4e13aa0f44635fe029a3cf91d727d270`.

OneClient logged 33 attack-downs on distinct client ticks, 33 swings, and 30 entity attack sends. Every down preceded its swing in the same tick. Every attack packet followed its swing and matched an authoritative handler in the uniquely aligned FIFO stream of 8,938 movement and 30 attack packets. The three MISS picks swung without an entity attack. All 30 entity attacks applied 1 HP at zero resistance. Attempt 22 killed Lunar at server tick 8462. Lunar's independently recorded hit during repositioning at server tick 9237 also applied 1 HP. The same-input damage/knockback check reproduced all 31 combat outcomes and velocity vectors. OneClient's tap-to-server median was 24 ms (range 13–28).

Aim age is measured from the first START sample with the latest body-yaw or pitch change above .01°, using the callback's monotonic recorder time. Voluntary movement between windows and fixed positions at the click are kept distinct.

| Attempts | OneClient tick(s) | Conditions and outcomes |
| --- | --- | --- |
| 1–2 | 420, 581 | Fixed marks and settled aim. One baseline hit and one deliberate miss. |
| 3–15 | 1953, 2103, 2205, 2390, 2872, 3140, 3511, 3604, 3711, 3809, 3919, 4001, 4067 | Fixed-mark turn-and-click hits on the sampled aim-change tick. |
| 16 | 4329 | Fixed-mark same-tick flick aimed 69° upward. Cached MISS and no C02. |
| 17–22 | 4408, 4977, 5068, 5198, 5293, 5367 | Six more fixed-mark same-tick hits. The last was lethal. |
| 23 | 6111 | After the death, OneClient was 2.28 blocks from its mark and Lunar was absent from the nearby aim sample. Cached MISS. |
| 24 | 6696 | Post-respawn same-tick flick. OneClient on its mark and Lunar .113 block from its mark. Hit. Keep separate from the matched-pose comparison. |
| 25–33 | 6845, 6999, 7106, 8202, 8316, 8404, 8569, 8658, 8749 | Nine fixed-mark settled hits with aim ages of .30–1.40 s. |

### Client and reference comparison

- START and attack-down agree on eye position, both yaws, pitch and target box for all 33 attempts. The cache value at START equals the callback value in all 30 hits and two of three misses. Only the post-death miss point changed slightly. The 30 hit points exactly match the ray from the recorded eye along the direct callback `getLook(1)` vector, intersected with the recorded box expanded by Java float .1. This comparison does not assume when the cache was populated. An earlier frame may have produced the same cache value.
- The direct OneClient look vectors exactly match the 65,536-entry reference trig calculation using **body yaw** on all 33 callback samples. A head-yaw ray predicts 25/33 cached pick kinds. Body yaw predicts 33/33. Seven of the 19 fixed-mark rapid hits (attempts 4, 6, 7, 15, 18, 20 and 21) and the post-respawn hit (24) discriminate between the hypotheses. For all eight, the click-time head yaw was 5.57–23.14° away from body yaw, END head yaw catches up to that body angle, and authoritative yaw at the attack handler still matches the click-time head angle to within .00002°. C02 is already on the wire before the END head update.
- In Lunar trial 1, four of nine fixed-mark same-tick hits discriminated in the same direction. The new capture's extra Lunar click also has a direct look vector that matches the 4,096-entry body-yaw alternative exactly. The two tested configurations share body-yaw targeting and differ in their trig tables. These matched-input observations support a client behavior difference from stock and do not establish a Lunar-specific advantage. The small number of human trials and the geometry sampled here do not rank either client's combat effectiveness.
- The installed stock 1.8.9 JAR independently corroborates the mapped fixture: `EntityLivingBase.getLook(1)` loads the head-yaw field, and `EntityPlayer`, `AbstractClientPlayer` and `EntityPlayerSP` do not override that method. Stock `EntityRenderer.getMouseOver` calls the virtual look method. This is a local bytecode check, separate from the headless mapped renderer fixture and the two live modded-client captures. It does not require a third live client to establish the stock ray.
- Keep mapped vanilla as the simulator default. A common, explicit body-yaw option may be useful for later live-client comparisons. Assigning two full profiles now would couple a demonstrated yaw choice to unrelated timing or physics differences. There is no evidence in this capture that the small trig-table differences change an outcome. No runtime profile was added. The 30 entity intersections were 1.511–1.681 blocks away. The 3-block threshold and repeated clicks in the same or adjacent ticks require their own trials.

Reproduce client/server packet pairing with `python3 -B -m physics.validate_duel recordings/duel.KcuSDoPj/server.jsonl recordings/duel.KcuSDoPj/lunar-main.jsonl recordings/duel.KcuSDoPj/oneclient-alt.jsonl --timing`. The ray comparison uses unrounded `aim` fields and `physics.targeting.look_vector` and `intersect_segment` as in trial 1.

## Targeting yaw option and boundary checks

The scheduled simulator supports `DuelConfig(targeting_yaw=TargetingYaw.BODY)` for Lunar/OneClient-oriented experiments. Stock head yaw remains the mapped default. The switch only selects the yaw used at the existing pick phase. Current pitch, cached click dispatch, stock trig, the delivered and interpolated target box, and server admission and damage are shared. The two live flick captures support the yaw choice. They do not establish a competitive advantage or a specific client patch. The [research registry](RESEARCH.md) records the historical crosshair/pick bug and duplicates. The installed stock JAR, libraries and asset index were present, but opening the official launcher reproduced an updater failure. The stock comparison uses local bytecode plus the mapped fixture.

The mapped renderer fixture checks forward center separations of 3.375 and 3.40625 blocks (inside/outside 3-block ray reach), and lateral angles at yaw zero with target offsets ±.375 and ±.40625 blocks (inside/outside the expanded box). These positions sit on the tracker grid. Its cached entity dispatch produces C0A/C02 twice. Its cached MISS produces only one C0A across two dispatch calls. The scheduled tests reproduce those wire sequences in both yaw modes and check that the two in-range entity attempts are admitted while only the first applies damage. A released miss followed by an in-range next-tick press emits the new attack, and a further consecutive press is rejected by resistance. A recorded Lunar flick regression distinguishes body/head yaw before the server has received the body turn. These are controlled geometry and queue-input checks. Live boundary outcomes and physical input callback bursts are pending the [manual trial](DUEL-VALIDATION.md#trial-3-stationary-reach-and-lateral-edges).

The original 11 windows and all 17 timing follow-up windows were rerun, including both follow-up input reconstructions. Head and body options gave identical aggregate position, motion, HP and ordering metrics in these windows. Opponent position RMS remained .09045/.10070 blocks. Combined order mismatches remained 410/528 and 569/814 ticks, with attack order mismatches 18/528 and 41/814. The same-input acceptance and velocity checks had no disagreements. The two human flick recordings were rechecked for integrity and their original hashes match. Neither contains same-client-tick attack-down bursts.

Mirrored latency benchmark, 320 episodes, seed 19, 360-tick cap, on the connected M4:

| Yaw source | 1 worker | 4 workers | Four-worker peak RSS sum | A/B wins / timeouts | Swapped disagreements | Digest |
| --- | ---: | ---: | ---: | --- | --- | --- |
| Head | 5,730 steps/s | 20,440 steps/s | 110.8 MiB | 154/154/12 | 0/160 | `3819599f` |
| Body | 5,646 steps/s | 20,582 steps/s | 111.1 MiB | 154/154/12 | 0/160 | `e99173c8` |

Each row is one timing sample per worker count. Head yaw retained its prior digest. Body yaw changed matchup outcomes, including Medium/Hard from 18/14 to 14/18 wins over 32 matches, despite equal mirrored aggregate slot totals. Both variants have comparable rollout cost in these runs. The scripted opponent's click prefilter remains the existing BotBrain port, and the simulator processes each emitted tap under the configured yaw mode.

```sh
bash test.sh
bash tests/reference/run-client-fidelity.sh "$MINECRAFT_189_CLASSPATH"
python3 -B -m physics.fidelity_check recordings/duel.wz4A5P1Z recordings/duel.YPgQMlFD --compare-body
python3 -B -m physics.benchmark --mode latency --mirrored-phases --episodes 320 --workers 1 4 --targeting-yaw body
```

**Readiness.** The simulator is suitable for the [bounded, offline proof of learning](RL-PROOF-OF-LEARNING.md) with single taps, subject to separate authorization. Complete the stationary live boundary and burst checks to finish this validation phase. Exact native polling/cache timing, tracker delays and injected-latency transfer remain open. Those limitations constrain live transfer and near-boundary claims. They do not require additional simulator features for the proposed Python experiment.

## Live turn-and-click validation, trial 3

The full stationary boundary session is preserved under `recordings/duel.eTnbP8fR/`. Lunar (ID 3), OneClient (ID 4) and the server passed schema, sequence, monotonic elapsed clock and normal-close checks. The two labeled client copies match their original files byte-for-byte. OneClient was grounded and stationary at `(-443.5, 4, -619.5)`, with body yaw, head yaw and pitch all zero. The visible Lunar box at each click was centered on the reported mark, with feet at Y 4. The matching server movement-handler states show the same feet coordinates, including on the misses. Both players were unarmored and Lunar held an iron sword without blocking. OneClient punched with an empty hand.

| Case | Lunar X / Z | Ray result from recorded eye and box | OneClient ticks | Cache and wire, both repetitions | Server result |
| --- | --- | --- | --- | --- | --- |
| Reach inside | −443.5 / −616.125 | 2.97499999 blocks | 247, 3176 | ENTITY 3, C0A then C02 | Ticks 1577, 4506, both accepted, 1 HP each |
| Reach outside | −443.5 / −616.09375 | 3.00624999 blocks | 1481, 3395 | MISS, C0A only | No attack request |
| Lateral inside | −443.125 / −617.5 | 1.59999999 blocks, ray .025 block inside lateral face | 2001, 3620 | ENTITY 3, C0A then C02 | Ticks 3331, 4950, both accepted, 1 HP each |
| Lateral outside | −443.09375 / −617.5 | No box intersection, ray .00625 block outside lateral face | 2500, 3987 | MISS, C0A only | No attack request |

All eight planned samples matched the mapped client ray and had the same cache at START and the input callback. The two extra callbacks remain in the raw trace. Tick 1193 was a staging-mark miss at a 3.60-block ray intercept and sent only C0A. Tick 3159 had a valid reach-inside ENTITY cache but no C0A or C02. Focus changed from false at START to true at the callback, consistent with a focus-acquisition click. The recorder does not show the internal click queue. The focused retry at tick 3176 hit. The full session therefore has 10 down callbacks, nine swings and four attack requests. Geometry reproduced all 10 recorded cache kinds.

The ordered OneClient stream of 4,077 movement reports and four attacks has a unique FIFO match to server handlers. C02 tap to handler was 13–18 ms. All four attacks targeted Lunar with zero pre-hit resistance and lowered HP from 20 to 16 over the session. Lunar received all four S12s, S19 hurt statuses and S06 health updates. Raw S12s were `[0, 2886, 3200]` for the centered hits and `[589, 2886, 3145]` for the lateral hits, identical across repetitions. The same-input diagnostic matched damage acceptance, final HP, resistance and wire velocity on all four. No server rejection was observed. These settled samples test the geometry and dispatch path with equal head/body yaw. They leave moving edges and click-burst timing open.

SHA-256, Lunar / OneClient / server: `a614ee23b0ed39af23a3f715bf3229627b717c5c74c5a19d8667f194c76dadb3`, `274896cdf64d57b95973428dd62bf18e550755d32f13aaa05ce1e7da7c5cae0f`, `d42339f3ace3aa94e9b6d7c0cdbb54fcfda1f3fc24cdd2b058f2adbe34ad4a1a`.

```sh
p=recordings/duel.eTnbP8fR
python3 -B -m physics.validate_duel "$p/server.jsonl" "$p/lunar-main.jsonl" "$p/oneclient-alt.jsonl" --timing
```

## Automated click-burst validation setup

The [macOS runner](DUEL-VALIDATION.md#trial-4-click-bursts) automates the server console, positioning, healing, J recorder control and timed Quartz button presses. The attack payload comes from the client after normal input handling. The analyzer reports requested and posted intervals, the observed LWJGL callback gap and tick assignment, cache and focus, C0A/C02 order, and authoritative disposition. The harness is separate from the game mod and gates on its own `127.0.0.1:25565` server, two local client connections and one selected foreground process.

Verified locally: the Quartz helper builds, the diagnostic server binds to loopback and shuts down cleanly, and the mapped renderer and click-dispatch fixture pass. The analyzer cross-checks the manual stationary-boundary capture (four accepted attacks, five MISS swings including staging, one focus-change ENTITY callback with no swing) and the OneClient flick capture (30 accepted attacks and three MISS swings). Every press in those two manual captures was in a distinct client tick. Synthetic regressions verify tick classification, socket checks and same-tick accepted/rejected packet accounting.

Live Quartz click-burst data are pending. The posting preflight reported missing macOS permission in the agent process, and neither client was connected to localhost at the time of the check. The pending session requires Terminal posting permission and both local account connections. The mapped fixture and manual controls support the bounded single-tap offline proof of learning, after separate authorization. They leave native same-tick burst behavior and synthetic-input delivery on this machine open.

The setup follow-up adds a separate `recorder-lab.jar`. Connected commands require the actual IPv4 loopback game socket on port 25565. The runner now joins the two already launched games, verifies the equipment and recorder state, prepares gameplay mode and camera, releases Lunar's mouse without Escape, and activates only OneClient. The experimental clicks still come from Quartz. Both regular JARs exclude the setup listener. The game processes were observed on the previous runner's loopback server. That session was left intact. Verification of the new preparation path in Lunar and OneClient requires replacing the JARs once and relaunching those two games.

The first two automated attempts ended with the Lunar join guard and cleanly shut down their empty loopback servers. Both lab instances answered status as disconnected. Lunar's startup log reports its WebOSR home as `screen=dummy`, with `/home` loading and `mainMenu=false`. The original guard required a vanilla main, multiplayer or disconnected screen and rejected the Lunar home. The revised guard checks session state before a fixed localhost connection. It reports the actual screen class and loaded-world/player/network flags. The setup-only run checks both clients’ game states and the foreground transfer, and saves that evidence before cleanup without requesting Quartz posting permission.

## Autonomous integration follow-up

The harness closed and updated both test clients, launched Lunar through its official loopback play link and OneClient through its CLI, and authenticated both players against its own loopback server. Lunar's launcher displayed a server label with a repeated port, even though the network socket and authoritative login used `127.0.0.1:25565`. The lab now checks the actual TCP endpoint and canonicalizes that loopback recorder label. After login the harness pins each gameplay TCP endpoint using the server's authenticated login lines. This avoids treating extra transient server-list pings as player connections.

The focus transfer in `recordings/click-burst.wfv6vfxe/setup.json` showed Lunar inactive and unfocused, OneClient active and focused, both in first-person Survival with menus closed, no armor or held item, and pause on lost focus off. The host subsequently reported OneClient foreground with its window at X=1712 and only one active display ending at X=1512. The runner now places an off-display game window on the main display, verifies the actual input point, and samples the settled aim after the server reset. Its mouse presses use native Quartz HID or session events. The recorder acknowledges a stimulus only after an explicit flush following the measured input window. Earlier captures showed valid late-flushed edges despite a provisional missing-acknowledgement message.

In `recordings/click-burst.3huri5y6/` the autonomous native run scored 22 complete click pairs before a later focus/window failure. Twelve on-target pairs emitted two C0A/C02 sequences, totaling twelve fresh 1-HP hits and twelve hurt-resistance rejections. They included three same-tick pairs, five consecutive-tick pairs and four wider pairs. The ten off-target pairs included four same-tick pairs with just one C0A, one consecutive-tick pair and five wider pairs. None emitted C02. The preceding `recordings/click-burst.73n_c2se/` independently covers the same four primary cases with eleven complete pairs. Keep all missed stimulus windows and partial runs in the local dataset.

The completed combined run is `recordings/click-burst.cmx4m6y8/`. With the same two clients and one server, it completed all 24 planned cases. The player moved 2.51665 blocks toward the commanded yaw in nine native forward ticks, and the matched server movement handlers showed 2.50925 blocks over the scored window. OneClient's toggle sprint was active during those nine ticks. The stationary targeting controls gave two accepted hits and two swings without C02. The separate 100 ms combat control sent two C02s and produced one accepted hit and one resistance rejection. All 18 click-burst cases produced complete native edges after bounded retries. Across the nine on-target pairs, the first attack applied 1 HP and the second was rejected by hurt resistance. None of the nine off-target pairs sent C02. Three off-target same-tick pairs each sent a single C0A. The on-target pairs split two/four/three across same/consecutive/wider ticks. The off-target pairs split three/three/three. There were no unassigned attack edges.

One targeting C02 was tapped after the client END row, within the same stimulus. The initial analyzer treated it as missing. FIFO payload pairing confirms the authoritative hit. The corrected analysis uses client tick markers for input grouping and the stimulus window for wire association. Reanalysis of the unchanged capture passed all controls. The three raw SHA-256s in Lunar, OneClient and server order are `f055008b61c9c36b2c81dfb46f269b02c6a9d778f1a85d40c476a3fb5d65c718`, `f4b60f62a213b227090ac5b574062115e77cf3d27335778ac1752de6ba459d24`, and `f9f09418a871725cc7ee851da0c679d11c2cd9029b88812bb6ff92943b129bbb`.

```sh
python3 -B -m diagnostics.integration --repeats 1 --experiment movement --experiment targeting --experiment combat --experiment click-burst
python3 -B -m diagnostics.analyze_click_burst recordings/click-burst.cmx4m6y8
```
