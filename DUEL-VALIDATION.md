# Validate a flat-ground duel on localhost

## Automated macOS integration suite

From SwordBot, run the lifecycle harness for the existing Lunar Forge 1.8.9 and OneClient 1.8.9 Fabric profiles:

```sh
python3 -B -m diagnostics.integration --experiment click-burst
python3 -B -m diagnostics.integration --experiment movement --experiment targeting --experiment combat
```

The harness verifies the built and deployed lab JARs and reuses matching, responsive clients. On an update or `--restart` it asks the test games to quit normally, deploys, then starts its own server and launches both clients. OneClient uses its installed-version launcher CLI. Lunar uses its official play link to exactly `127.0.0.1:25565` with the launcher's selected Forge 1.8.9 profile. The lab and its TCP checks verify the actual game endpoint and both distinct client processes. The harness refuses to adopt an occupied port without ownership of its console. If native input permission is missing in the invoking process, the harness starts a Terminal child and preserves its log under `out/integration-terminal.*`. Terminal needs Accessibility permission. [Lunar play link reference](https://lunarclient.dev/deep-links/play)

Use `--setup-only` to verify the connected games and the focus transfer before collecting input. A single invocation can select each experiment once and keep both games connected across them. The runner restores positions, HP, resistance and aim before each stimulus. `movement` holds native W for 450 ms and checks both client and server forward displacement. `targeting` brackets the two stationary edges with native single taps. `combat` sends centered native click pairs 100 ms apart. `click-burst` varies the spacing and classifies actual tick membership. All synthetic button and key transitions go through the game's OS input path. The native helper validates the loopback socket, raises the OneClient window and verifies the foreground PID. No client lab command dispatches attacks or movement.

The bounded `Trial` plans in `diagnostics/experiments.py` specify pose, cache, input and interval. New experiments can reuse connection setup, focus, resets, recorder lifecycle, manifests and the analyzer. Future policy evaluation can use the same native input adapter after defining its client-visible observations and bounded input policy. Policy execution and training are outside this harness. The server and native inputs remain localhost-only. The helper moves an off-display game window onto the main display and checks that the native pointer is inside an unobstructed gameplay window before clicking. Recorder flushes run after the stimulus so buffered records are visible to the acknowledgement check. Retries use a fresh reset and are labeled separately with their Quartz route. Completed or partial runs stay under the printed `recordings/click-burst.*` directory with the stimulus manifest, raw capture copies, setup evidence and console log. Known setup, input, socket and coverage failures return a nonzero status.

## Setup

1. Stop any existing localhost server from its console with `stop`. From SwordBot run `bash server.sh --duel-trace`. The opt-in agent builds against the pinned vanilla 1.8.9 JAR and the launcher checks loopback binding. Keep the terminal open and note the printed `recordings/duel.*/server.jsonl` path.
2. Install the rebuilt `out/recorder-only.jar` in both 1.8.9 profiles. Remove any other SwordBot or recorder copy from those profiles. Use two Forge-compatible profiles such as OneClient's configured 1.8.9 profile.
3. Join `localhost` with exactly two Survival players, A and B. Wait at least four seconds after joining or respawning so respawn protection expires. Use unenchanted swords, empty armor slots, and an empty hotbar slot for punches. In the server console run `gamerule naturalRegeneration false`.
4. To position the players two blocks apart in the existing arena, run the following console commands. Replace the placeholders with the local in-game names. Reposition only between trial windows.

   ```text
   tp <A> -443.5 4 -619.5 0 0
   tp <B> -443.5 4 -617.5 180 0
   ```

5. Press **J** in each client to start recording. Stand still for at least two seconds before the first action and between trial windows. After the final action, wait two seconds, press **J** in each client, then use `stop` in the server console. Keep the three raw JSONL files local and note the trial order and any mistakes.

## Minimum trial windows

| Window | Sequence |
| --- | --- |
| Movement and close pass | B holds still. A walks straight toward B for about half a second, releases W, then strafes past B at close range. Stop. A taps jump once and both hold still until landing. No attack in this window. |
| Isolated hits and sword block | Reset to the positions above between hits. A punches B once while standing still. Reset, then A sprints toward B and punches once before contact. Reset, then A uses an unenchanted iron sword while B holds right-click with a sword for one second before the hit. Release right-click after impact. Repeat the iron-sword hit with B's sword out and right-click released. |
| Closely spaced and opposed attacks | From the reset positions, A double-clicks with empty hands, releases attack, then waits a second and clicks again if still in reach. Reset, then A punches, immediately switches to an iron sword and clicks again. Repeat a few times if needed to capture both early and late follow-ups. Finally, with a human on each client and empty hands, count down and both click once. Try up to five times, repositioning and waiting for resistance to expire each time. Only attempts in the same server tick count as simultaneous evidence. |

## Bedwars block-hit control

See [the completed control](BLOCK-HIT-RESULTS.md) for the preserved logs and results.

Use the localhost setup and current lab recorder on both 1.8.9 clients. This single trial measures whether left clicks are drained while blocking or on the release tick, and whether attacking from idle can dispatch C02 before C08.

1. Give A an unenchanted iron sword, leave B idle and unarmored, and use the two-block marks above. Both recorders should be on. Keep A focused and aim at B's chest.
2. Hold right-click for about one second. While still holding it, tap left-click once. Then release right-click and tap left-click as close to the release as possible. Record which attempt appeared to hit.
3. Reset both positions from the console, heal B with `effect <B> 6 1 3 true`, and wait two seconds. Refocus A and wait for its crosshair to settle. From an unblocked state tap left-click and press and hold right-click nearly together. Release after half a second.
4. Keep both recordings through up to three repetitions of steps 2–3, restoring positions and health between attempts. Stop both recorders with J and shut down the trace server normally. Preserve all three raw logs. Group by recorded tick boundaries and report attack/use edges, C0A, C02, C08, C07 and the authoritative damage result for each attempt.

Heal between windows if needed, and keep healing and teleporting outside comparison windows. If you only have one human operator, complete the other windows and leave the opposed-input trial pending.

## Replay and interpretation

List attack and hurt landmarks first. Use wall time to locate each trial, then inspect corresponding attack, hurt, velocity and movement landmarks. The elapsed clock is monotonic within each file.

```sh
python3 -B -m physics.validate_duel recordings/duel.XXXXXXXX/server.jsonl path/to/A.jsonl path/to/B.jsonl
python3 -B -m physics.validate_duel recordings/duel.XXXXXXXX/server.jsonl path/to/A.jsonl path/to/B.jsonl \
  --after SERVER_TICK A_TICK B_TICK --ticks 40 --floor-height 4 --seed 0 --events
```

Replace the three tick arguments with the settled end-of-tick snapshots immediately preceding the trial. Start outside resistance with both players grounded and neither sprinting. Prefer a nonblocking baseline. An active block is supported when both streams agree at the anchor. Keep the paths, anchors, duration, seed and any plausible one-tick alignment alternatives with the results. Local keys and aim come from client tick snapshots. By default, attack press counts come from outgoing player attacks. For timing captures, `--attack-source edge --block-source edge` tests raw attack presses and explicit use-up callbacks. Unreported use-up callbacks can leave predicted block active. Input sampling and uncertain cross-stream alignment can contribute to errors.

The free-running replay initializes once. It reports RMS, maximum and final position, motion and health errors, state mismatches, and differences in ordered attack IDs and S12 vectors. It does not reset predictions to later observations. Early model termination reduces the number of ticks compared. Server order comes from the trace. Packet send and receive can fall on different sides of an aligned tick boundary.

The same-input probes diagnose individual mechanics separately. The damage probe uses recorded server hit-time inputs to compare actual acceptance, raw damage, resistance, health, retained server motion and S12. The probe reconstructs the attack attribute from the selected item at the preceding living update. For near overlap it compares only wire Y because vanilla's random direction is unavailable. The motion probe supplies the recorded pre-handler states and the accepted movement report to the same movement-handler function the duel uses, then compares both players' post-handler motion. Neither probe updates the free-running duel.

## Mapped hook scopes and verification

The server agent uses the local Mojang 1.8.9 JAR pinned by `server.sh`. Member names were matched to the project's MCP stable 22 mappings. It reuses the recorder's ordered JSONL buffer, records exactly two players in the same dimension, and uses entity IDs without account names.

| Mapped site | Evidence |
| --- | --- |
| `MinecraftServer.tick` | Server tick number and ordered boundary snapshots. |
| `NetHandlerPlayServer.processUseEntity`, `processPlayer`, `processEntityAction`, `processPlayerDigging`, `processPlayerBlockPlacement`, `processHeldItemChange` | Pre/post events after the main-thread gate, with attack target, movement report, sprint action, use/release, or slot. |
| `EntityPlayerMP.onUpdateEntity` and `attackEntityFrom` | Living update snapshots inside movement processing, and raw player damage and acceptance. |
| `NetHandlerPlayServer.sendPacket` | S19 hurt and S12 velocity sends, with target and recipient, plus S06 health and recipient in the updated agent. |

Snapshots include server position, motion, orientation, sprint, blocking, fall distance, health, armor, selected item, resistance and last damage. The client recorder adds held item and armor to its existing tick schema. Hooks run inline and can add timing overhead. Client packet order reflects the recorder's tap, while server order reflects execution on the main thread.

The pinned server booted and shut down cleanly with the agent in a disposable loopback world. JVM verification and disassembly checked the injected hook sites. Both recorder JARs built. Regression tests exercise capture integrity, ordered damage and velocity, motion comparisons, and prediction across an intentionally perturbed observation. See [DUEL-VALIDATION-RESULTS.md](DUEL-VALIDATION-RESULTS.md) for the first live two-player measurements and reproduction commands.

## Targeted timing follow-up

The completed run and before/after results are in [DUEL-TIMING-RESULTS.md](DUEL-TIMING-RESULTS.md).

Use the rebuilt `out/recorder-only.jar` in Lunar and OneClient. Start the existing server with `bash server.sh --duel-trace`, join using the literal address `localhost`, use the two-block setup above, and start both recordings with **J**. The extra timing rows are enabled on `localhost` or `127.0.0.1`, with an optional port.

1. **Input and movement markers.** With both players at rest, give each window focus once. On each client, tap left-click into empty space and hold right-click with an iron sword for about two seconds, then release. Stand still for another two seconds. This checks that both clients emit attack/use down and up edges, and shows how C03 reports cluster around a focus change.
2. **Blocked and released hits.** Restore the two-block positions. Have Lunar hold right-click with a sword while OneClient lands one standing iron-sword hit. Release and wait two seconds. Reposition and repeat with Lunar deliberately unblocked. If using one operator, reproduce the focus switch from the original test and note whether right-click was physically held when focus changed. Record what happened if the input did not carry through. Heal or reposition only between trials.
3. **Slot and attack order.** From the same positions, Lunar punches with an empty hand, switches immediately to the iron sword and clicks once. Repeat three times, waiting at least two seconds and restoring position and health between attempts. Keep any aim miss and note it. The raw attack edge and the absence of C02 can be compared independently of slot and movement order.
4. Wait two seconds, press **J** in both windows and run `stop` in the server console. Retain both client paths, the printed server trace path, the trial order and any focus change notes.

Use `python3 -B -m physics.validate_duel SERVER A B --timing` to confirm the new rows. The `start` record should contain `"timing":true`. Verify each client has `tick_start`, `input` and `move_send`, and verify `slot_send` for Lunar. Confirm use/release on each client after an active sword block and S06 after damage. If a client omits the input callback rows, keep the recordings and identify its profile. START/END rows and the Netty tap still give tick and wire ordering. The first or last client tick can be partial when J toggles recording.

Match C09 by slot and C03 by connection order, field presence, position/look when supplied, and ground bit. Start with distinct reports when lining up the stream. Identical stationary C03 runs alone cannot uniquely anchor the client and server files. An input row marks a Forge/LWJGL callback during polling. A send or receive row marks the local Netty tap. Only the existing server hook records authoritative main-thread handler execution. Compare server S06 send against the recipient tap and its next observed tick health. Keep these observations in the diagnostic comparison and run the prediction on declared clock and delay settings.

## Targeted turn-and-click validation

Use one capture per manual trial. Use the setup above with Lunar as A and OneClient as B, both in first person and Survival, with empty hands, no armor, and sprint disabled. Keep the attacker's window focused within each window. Preserve misses, suppressed swings, duplicate clicks and accidental inputs. Leave two seconds of quiet at each end. If repositioning, keep the recording running and let the clients settle before the next attempt.

### Trial 1. Stationary turn and single click

1. Start both recorders at the two-block marks. From the centered crosshair, have Lunar punch once while both players are still. Reset the target to its mark and wait two seconds.
2. Turn Lunar to face just to the side of the target at eye height and let the aim settle. Tap attack once to establish a clear miss. Release completely.
3. From the same off-target aim, flick onto the target and tap attack as part of the same hand motion. Repeat six times, restoring the target to its mark after any hit. Wait two seconds between attempts. Keep the view level.
4. Repeat six times with the deliberate control. Turn onto the target, wait about half a second without moving the mouse, then tap attack once. Preserve any unexpected misses.
5. Stop both recordings with **J** and stop the server normally. Record the two client filenames and server trace path if visible.

Human timing does not assign attempts to a tick. Classify them from START, input-edge and END markers, actual changes in body yaw, head yaw and pitch, and the cached pick. The loopback-only `aim_samples` flag indicates that START rows have the viewer eye, body yaw, head yaw, pitch and nearby player boxes. Attack-down callbacks also sample the existing `objectMouseOver` without recalculating it. This is the input callback's snapshot, not a hook inside click dispatch. In the installed mapped Forge client, START precedes the tick's `getMouseOver(1)`, the Forge input callbacks occur during polling, and `clickMouse` runs after polling. Render frames can also refresh the pick outside this sequence. Use wire order and tick markers together if a client profile departs from the mapped sequence.

Compare cached picks with same-input rays using START and callback poses, keeping body-yaw alternatives separate from head-yaw comparisons. Use C0A and C02 to distinguish swings without entity targeting from emitted entity attacks. A C02 with a matched damage handler and rejected damage is a server-side rejection. A swing without C02 and an input with no swing are separate observations. Check the server admission and damage rows before assigning a cause. In later captures, isolate lateral-edge, reach, rapid-click and moving-target cases. Compare client-visible and server-authoritative boxes only as a diagnostic for delayed views.

### Trial 2. OneClient stationary turn and single click

Use the latest passive recorder in both clients. Swap the roles and keep the same two-block marks, with OneClient attacking from the south mark at yaw 0 and Lunar stationary at the north mark. Use first-person Survival, empty hands, no armor or sprint, and the same regeneration setting. Keep any aim, input or combat settings consistent with the earlier capture and note changes.

1. Record both clients. Let the spawn poses settle for two seconds. On OneClient, make one centered hit and one settled miss at eye level.
2. Make eight single-click flick attempts from about 25–35 degrees off target. Alternate the starting side. Turn onto Lunar and tap as part of one motion. Reset Lunar after every hit, wait two seconds between attempts, and keep OneClient on its mark.
3. Make four settled controls from the same off-target aim. Turn onto Lunar, stop the mouse for about half a second, then tap once. Use the same resets. Finish and preserve the three traces as in trial 1.

The extended loopback recorder includes the existing cache at START and the input callback, plus the viewer's direct `getLook(1)` at attack-down. Neither sample invokes the renderer pick. Mouse rows include the LWJGL event timestamp. Compare it within the mouse event stream and use trace ordering and the client tick field for dispatch grouping. This timestamp describes the device event supplied by LWJGL and does not prove a physical switch transition. Use the matched C0A/C02 and server handler stream as independent evidence when classifying inputs.

### Trial 3. Stationary reach and lateral edges

Use OneClient as the attacker and Lunar as the target. Follow the localhost setup above with both passive recorders and the diagnostic server running. Empty both hands, remove armor, turn off toggle sprint and stay in first-person Survival. The target stays idle. Set the attacker with `tp <OneClient> -443.5 4 -619.5 0 0`. Keep the attacker on that mark without moving the mouse or pressing a movement key.

Run the following Lunar teleports in order from the server console, substituting the Lunar account name. Before each case, first send Lunar to a staging mark with `tp <Lunar> -443.5 4 -615.5 180 0` and wait one second. Moving directly between adjacent marks can fall below the tracker update threshold. Teleport from staging to the case mark, wait two seconds, focus OneClient, and tap attack once. Keep the mouse still and avoid generating an attack when focusing the window. Repeat the sequence once with the same staging and settling waits.

| Case | Command | Mapped expectation |
| --- | --- | --- |
| Reach inside | `tp <Lunar> -443.5 4 -616.125 180 0` | Entity intercept at ~2.975 blocks |
| Reach outside | `tp <Lunar> -443.5 4 -616.09375 180 0` | Intercept at ~3.00625 blocks, past reach |
| Lateral inside | `tp <Lunar> -443.125 4 -617.5 180 0` | Target center offset .375 within expanded box |
| Lateral outside | `tp <Lunar> -443.09375 4 -617.5 180 0` | Offset .40625 outside expanded box |

Record both clients continuously. If focus or movement interferes, preserve the attempt and repeat that mark. Stop both recordings with J and shut down the server normally. Classify from measured visible positions and actual look vectors. A position command gives intended coordinates, and adjacent 1/32-block marks may be sensitive to tracker quantization and refresh cadence. For each down edge report the cache, C0A, C02, resolved server target, admission and accepted damage. Keep any apparent disagreement between expected and live pose, cache or outcome.

### Trial 4. Click bursts

With both games closed, run `python3 -B -m diagnostics.click_burst deploy --launch`. The command builds the lab JAR when its inputs change, detects the Lunar 1.8.9 Forge folder and OneClient's 1.8.9 Fabric/Ornithe cluster, and verifies the installed SHA-256 in both. It backs up superseded SwordBot JARs under `out/recorder-lab-backups/`. OneClient uses the matching official CLI to disable superseded imports and register the current JAR. The command checks the published CLI checksum on download and caches it under `out/`. `--launch` starts the OneClient game and requests Lunar's launcher. In Lunar, choose the 1.8.9 Forge profile and press **Launch Game**. Omit `--launch` to install without opening the games. The lab artifact contains the same recorder and a setup-only command listener. `recorder-only.jar` and `bot-and-recorder.jar` exclude the listener. [OneClient releases](https://github.com/Polyfrost/OneLauncher/releases) · [Lunar launcher guide](https://www.lunarclient.com/news/getting-started-with-lunar-client)

If a prior runner still owns port 25565, cancel it in its Terminal with Ctrl+C. A separately launched server can be stopped from its console with `stop`. The new runner starts and owns a fresh diagnostic server. For macOS permission, run `python3 -B -m diagnostics.click_burst probe` in Terminal. If posting permission is missing, enable Terminal in **System Settings → Privacy & Security → Accessibility**, reopen Terminal and rerun the probe. If macOS identifies the native helper, grant its local path for the experiment.

For each run, launch both logged-in, windowed 1.8.9 games to their menus and execute:

```sh
python3 -B -m diagnostics.click_burst run
```

Add `--setup-only` to verify both games and the focus transfer before starting any recordings or posting mouse clicks. This mode uses normal macOS app activation and does not require Quartz posting permission. The `setup.json` in the printed run directory records the two pre-join screen classes and session flags, plus the gameplay and foreground checks if setup succeeds.

The runner joins both games to `127.0.0.1:25565`, matches accepted TCP connections to the Lunar and OneClient Java processes, and reads the player IDs and names from the two local games. It sets Survival via the server, selects an empty hotbar slot if needed, verifies that armor slots are empty, clears sprint and confirms that both recorders are stopped. It switches both views to first person, disables pause on lost focus for the session and closes menus. Lunar releases the captured mouse without Escape. The macOS helper then activates OneClient and the runner verifies that only OneClient needs active gameplay focus. Keep the keyboard and mouse untouched during collection. If the lab reports armor, a full hotbar, fullscreen, an existing recording, or a login error, correct that specific condition and rerun. The runner leaves player inventory contents intact.

The setup listener accepts a fixed localhost join while the client has no loaded world, player, connection handler, integrated server or vanilla connecting screen. This permits vendor home screens such as Lunar’s web UI. Setup and passive recorder commands require the actual game socket to connect to `127.0.0.1:25565`. During the measured trials, the runner teleports and heals on the server console, checks authoritative setup and the attacker’s current cache, and uses Quartz left-down/up events posted to the foreground LWJGL process. The native helper checks its own target's loopback socket and active window. Gameplay polling, picking, packet generation and damage remain the normal client/server path. The lab stops the two recorders without switching window focus and restores the original in-memory pause, perspective and hotbar selection at cleanup.

Default seed 19 shuffles three repetitions of nine intervals (6, 15, 30, 45, 55, 75, 100, 150 and 200 ms) for yaw 0° and yaw 30°. The runner varies the post offset by 0–49 ms. Actual post gap, LWJGL event gap and client tick grouping are independent measurements. Use `--repeats` and `--seed` for an additional run if a timing class is absent. The raw traces and stimulus manifest stay local under the printed `recordings/click-burst.*` directory.

```sh
python3 -B -m diagnostics.analyze_click_burst recordings/click-burst.XXXXXXXX
python3 -B -m diagnostics.analyze_click_burst recordings/duel.eTnbP8fR --manual
```

The analyzer assigns callbacks to stimuli using same-host wall timestamps and classifies their delivery using actual START/END markers. It pairs C02 sends to authoritative handlers using the ordered C03/C02 stream. Keep incomplete/unassigned callbacks, and distinguish a miss, a no-swing focus event, a sent attack with no damage call and a hurt-resistance rejection. The smoke check requires at least one LWJGL attack callback after the first pair. If the game rejects synthetic input or focus cannot be established, keep the logs. Quartz event timing is synthetic and varies with OS scheduling. Until a live capture has both same-tick and consecutive-tick cases, the mapped fixture supplies deterministic dispatch coverage and the native timing comparison remains open.
