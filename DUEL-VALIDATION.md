# Validate a flat-ground duel on localhost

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

Heal between windows if needed, and keep healing and teleporting outside comparison windows. If you only have one human operator, complete the other windows and leave the opposed-input trial pending.

## Replay and interpretation

List attack and hurt landmarks first. Use wall time to locate each trial, then inspect corresponding attack, hurt, velocity and movement landmarks. The elapsed clock is monotonic within each file.

```sh
python3 -B -m physics.validate_duel recordings/duel.XXXXXXXX/server.jsonl path/to/A.jsonl path/to/B.jsonl
python3 -B -m physics.validate_duel recordings/duel.XXXXXXXX/server.jsonl path/to/A.jsonl path/to/B.jsonl \
  --after SERVER_TICK A_TICK B_TICK --ticks 40 --floor-height 4 --seed 0 --events
```

Replace the three tick arguments with the settled end-of-tick snapshots immediately preceding the trial. Start outside resistance with both players grounded and neither sprinting. Prefer a nonblocking baseline. An active block is supported when both streams agree at the anchor. Keep the paths, anchors, duration, seed and any plausible one-tick alignment alternatives with the results. Local keys and aim come from client tick snapshots. Attack press counts come from outgoing player attacks, so missed and suppressed clicks are absent from the input reconstruction. Input sampling and uncertain cross-stream alignment can contribute to errors.

The free-running replay initializes once. It reports RMS, maximum and final position, motion and health errors, state mismatches, and differences in ordered attack IDs and S12 vectors. It does not reset predictions to later observations. Early model termination reduces the number of ticks compared. Server order comes from the trace. Packet send and receive can fall on different sides of an aligned tick boundary.

The same-input probes diagnose individual mechanics separately. The damage probe uses recorded server hit-time inputs to compare actual acceptance, raw damage, resistance, health, retained server motion and S12. The probe reconstructs the attack attribute from the selected item at the preceding living update. For near overlap it compares only wire Y because vanilla's random direction is unavailable. The motion probe supplies the recorded pre-handler states and the accepted movement report to the same movement-handler function the duel uses, then compares both players' post-handler motion. Neither probe updates the free-running duel.

## Mapped hook scopes and verification

The server agent uses the local Mojang 1.8.9 JAR pinned by `server.sh`. Member names were matched to the project's MCP stable 22 mappings. It reuses the recorder's ordered JSONL buffer, records exactly two players in the same dimension, and uses entity IDs without account names.

| Mapped site | Evidence |
| --- | --- |
| `MinecraftServer.tick` | Server tick number and ordered boundary snapshots. |
| `NetHandlerPlayServer.processUseEntity`, `processPlayer`, `processEntityAction`, `processPlayerDigging`, `processPlayerBlockPlacement`, `processHeldItemChange` | Pre/post events after the main-thread gate, with attack target, movement report, sprint action, use/release, or slot. |
| `EntityPlayerMP.onUpdateEntity` and `attackEntityFrom` | Living update snapshots inside movement processing, and raw player damage and acceptance. |
| `NetHandlerPlayServer.sendPacket` | S19 hurt and S12 velocity sends, with target and recipient. |

Snapshots include server position, motion, orientation, sprint, blocking, fall distance, health, armor, selected item, resistance and last damage. The client recorder adds held item and armor to its existing tick schema. Hooks run inline and can add timing overhead. Client packet order reflects the recorder's tap, while server order reflects execution on the main thread.

The pinned server booted and shut down cleanly with the agent in a disposable loopback world. JVM verification and disassembly checked the injected hook sites. Both recorder JARs built. Regression tests exercise capture integrity, ordered damage and velocity, motion comparisons, and prediction across an intentionally perturbed observation. See [DUEL-VALIDATION-RESULTS.md](DUEL-VALIDATION-RESULTS.md) for the first live two-player measurements and reproduction commands.
