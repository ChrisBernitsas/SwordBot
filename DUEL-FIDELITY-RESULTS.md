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

### Localhost follow-up protocol

Use only the rebuilt passive `out/recorder-only.jar` in the two clients. Start `bash server.sh --duel-trace` and join literally `localhost`. Use the flat floor, no armor and no regeneration, with both clients recording via J. Stop and save both before stopping the server. Keep the three local files and label the attempts with notes.

1. **Sprint clear versus restart.** At a safe distance, start sprinting straight toward the stationary partner and land one bare-hand hit with forward and sprint held through the click. Reset after health and resistance settle. Repeat but release forward at the click and leave sprint held. Compare attacker C0A, C02, C0B, displacement, and server pre/post sprint. This distinguishes immediate restart from a stop visible on the wire.
2. **Rejected sprint attack.** Use a stationary lit target and a close start. Land an initial walking punch, follow the target, then sprint and attempt a second bare-hand click before ten server ticks have elapsed. Repeat a few short attempts and wait at least two seconds between trials. Retain a trial only as the claimed rejection case if the server logged C02 with sprint true and rejected equal damage above resistance 10. Preserve misses and other trials as separate evidence. This tests whether the locally predicted slowdown persists when the server explicitly rejects the C02.
3. **Pose, head yaw and arrival.** Keep the observer stationary facing the partner. The partner walks straight, stops, makes one small turn and then one clear quarter-turn, jumps once and lands. Leave two seconds of idle time between actions. Repeat with the views swapped. Compare the observer's signed `track_relative`, `track_absolute` and `track_head` rows with client START/END pose and the server trace. This tests on-ground transitions, threshold and head/body timing, and whether pose interpolation was restarted by packets arriving before a client tick. Recorder hooks have build coverage. Their behavior on both live profiles is pending.
