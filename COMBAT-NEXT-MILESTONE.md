# SwordBot settings, integrity rules and staged continuation

## Client setup

The shared Forge-compatible artifact uses a standalone settings menu. OneClient's installed OneConfig has a native HUD registration API, but using it requires a separate Fabric/PolyCompose integration. This build keeps the existing, independently persisted keystrokes, statistics and diagnostics panels and their layout editor under one menu. No Right Shift changes or additional client dependency are required.

- **F12** opens SwordBot settings. Set another key in **Options → Controls → SwordBot**. **F8** enables or disables the standalone localhost bot or the private-duel controller. Model, inference, CPS (1–30), local difficulty and HUDs are configured from F12.
- The six model choices are V2A (39M), V2B (40M), A223, B223, A-q2 and B-final. A fresh profile starts at B223 greedy and 10 CPS. The three-press client-tick ceiling and per-second rolling budget still apply.
- **HUD layout and visibility** opens the editor. Drag a panel or its lower-right resize handle. The Visibility page controls each panel and its key or stat labels. Escape returns to settings. Expanded diagnostics show local inputs and state. Authoritative round statistics and scoped packet rates come from the localhost workflow.
- Model, CPS, mode and target preferences persist in `config/swordbot.properties`. HUD preferences persist in `config/swordbot-huds.properties`. Rebinding persists through Minecraft's Controls. Enablement is deliberately reset on reconnect or world change and is never persisted.
- The managed localhost server still owns the opponent, CPS, kits and round lifecycle. Use the [managed commands](SETUP.md#managed-rounds-from-lunar) for these. The menu does not rewrite server round settings.

### Authorized CompMC private duels

With OneClient closed, run:

```sh
cd "$HOME/Desktop/Bedwars AI/SwordBot-terrain-fall"
../SwordBot/out/rl-venv/bin/python -B -m diagnostics.compmc_duel --install
```

The command builds locally, bundles the six frozen checkpoints, backs up the old OneClient artifact and verifies a single installed JAR. Without `--install` it builds and verifies the artifact without touching either client.

1. Launch OneClient 1.8.9 Fabric and connect to `compmc.net` manually. KDK0 is the default opponent. Obtain CompMC administrator approval for automated play against any other opponent before testing. Recording on CompMC stays disabled under the gameplay-only permission.
2. Open F12, enter the exact username and click **Set target** before arranging the duel. Confirm the approval prompt for a new opponent. The selection persists across restarts. An empty field restores KDK0. Set the model, inference mode and CPS on the same screen.
3. Arrange the private duel manually, close the menu and press F8. The controller waits for the server to confirm the selected opponent in the private duel, for the opponent to load within 100 blocks, and for both players and the window to be ready. Spectators can be present. Changing the selected opponent clears prior match confirmation.
4. Inputs release during detected same-world round transitions, missing targets, death and menus. The controller refreshes the target entity and rebinds observations when a valid round resumes. An ended match requires fresh private-duel confirmation. Disconnects and world changes require another manual enable. Press F8 or use **Disable** to stop at once. Disable before editing inference settings.

Policy turns and taps use the existing client path and ordinary pick. The pre-existing final outbound safety veto still drops an attack on the wrong entity ID. Policy output uses key bindings and camera angles. The Forge build passes. Java and Python chose the same actions across 6,239 decisions at 1, 10 and 30 CPS, with zero observation difference and a maximum logit difference of 3.81e-6. Scope tests cover spectators, exact target admission and the same-world transition pause. Live confirmation formats in each CompMC mode and the GUI on the installed client still need a manual check. No deployment or connection was made during verification.

## Simulation rules

| Sword handling | Blocking synchronization | Use |
|---|---|---|
| Normal | Vanilla | Default historical replay and diagnostic comparison. The selected-stack S2F can invalidate local object identity while the server still treats the sword as active. |
| Normal | Corrected | Keep ordinary client and server wear. When a currently active local block goes away implicitly, enqueue one release through the simulated outbound FIFO before the movement report. Explicit releases remain single packets. |
| Unbreakable | Vanilla or corrected | Disable modeled sword wear in both copies. Accepted attacks no longer trigger durability-driven slot corrections. Corrected mode independently handles other implicit use clears. |

These are orthogonal options in `CombatRules`. Only sword wear is modeled. Armor wear, mending, full transactions and Unbreaking are outside the represented inventory. Corrected blocking is an experimental simulation ruleset, not stock behavior or a change to the live controller. In-flight propagation and handler delays still apply. Training should use both flags below, so the inventory-wear exploit cannot drive reward and remaining implicit clears have a causal release. Use ordinary vanilla when characterizing live behavior. See [the stock stale-use audit](COMBAT-INTEGRITY-SWORD-USE.md).

The native library uses ABI 12. Rebuild it after checkout:

```sh
cd "$HOME/Desktop/Bedwars AI/SwordBot-terrain-fall"
PY=../SwordBot/out/rl-venv/bin/python
"$PY" -B -c 'from physics.native_event_wave import build; build("out/wave-terrain-abi12.so")'
```

## Terrain validation

The reference tests reran 516 axis-clipping cases against the stock 1.8.9 server JAR and added 10 independent mapped-client `Entity.moveEntity` controls. They exercise grounded and airborne sneak at a narrow edge, upward displacement before leaving support, a diagonal approach, bridge seams, wall collision and landing. All 10 matched position and grounded state. In the upward-step controls, sneak can trim the first displacement when that tick starts grounded. Once airborne it cannot prevent later edge crossing. This is compatible with knockback carrying a crouching player into the void. The native test executes both stances with applied melee knockback, asymmetric latency and terminal checks.

The preserved stock server landing controls establish zero damage for the short drop and 2 HP for the larger unenchanted drop, even when blocking with diamond armor. Protection IV on all four pieces gave recorded losses of 0.64 and 0.96 HP, within the predicted range. The vanilla trace also confirms rejected and stronger fall damage inside melee resistance. These are server-handler results. Live Lunar/OneClient terrain trajectories and the delay from first below-world position to death remain open. The simulator's immediate arena cutoff is a deliberate termination rule.

### First manual trial: bridge edge

1. Keep the bot off and turn off Toggle Sprint on both clients. Start `bash server.sh --duel-trace --isolated-world` from the worktree. Connect both clients directly to `127.0.0.1:25565`. Use one passive recorder per client. Existing recorder JARs are fine.
2. At the server console, run `gamemode 3 iB4NANA_`, `gamemode 3 SplitSplat72`, and teleport both near `-442.5 6 -623.5` to load the area. In a separate Terminal, generate and save the bridge:
   ```sh
   PY=../SwordBot/out/rl-venv/bin/python
   "$PY" -B -m diagnostics.terrain_lab layout --layout bridge > out/next-manual-bridge-layout.json
   "$PY" -B -m diagnostics.terrain_lab commands --layout bridge
   ```
   Paste the printed setup commands into the isolated server console.
3. Run `tp SplitSplat72 -442.50 4 -623.50 0 0`, `tp iB4NANA_ -442.50 4 -616.50 -90 0`, `clear iB4NANA_`, `clear SplitSplat72`, `gamemode 0 iB4NANA_`, and `gamemode 0 SplitSplat72`. Press J once on each client to start recording. Leave OneClient parked.
4. On Lunar hold **Shift+W** for two seconds. Release both for one second. Use the same console `tp iB4NANA_ -442.50 4 -616.50 -90 0` to reset. Hold **W alone** for one second and then release. Wait for the fall and terminal state. This pair measures edge support with and without the grounded sneak guard.
5. Press J on both clients and stop the server with `stop`. Keep the two recording files, the server JSONL path printed at startup, and the layout file. Record the order of the two attempts.

The [live bridge-edge replay and remaining controls](TERRAIN-EDGE-RESULTS.md) record the completed pair and give exact commands for the side punch, bridge crossing and short and long drops. For the irregular layout, use the same commands and isolated workflow with `--layout irregular`. Start Lunar at `-445.5 4 -626.5 0 0` and park the other client out of the route. Walk along positive Z across the first connector to `z=-617.5`, turn east on the next room until `x=-441.5`, and turn south again to cross the second connector. Stay on the room when changing direction. Record any falls or wall contacts rather than resetting mid-attempt. Replay each trial against its saved layout using the trace comparison in the terrain runbook.

## Prepared training continuation

The launcher restores the full resident A state at iteration **8320** (A-q2) and B at **16704** (B-final), including the actor, critic, both optimizers and lineage counters. The extracted actors match those bundle tensors exactly. Existing snapshots from the completed overnight archive remain eligible historical opponents. New resident arenas start with independent fresh streams and no carried packet queues. The terrain residual starts with zero effect on policy logits.

- Start with bounded flat fights and a 90-second administrative limit. Use natural defeat as the terminal objective and value bootstrap for administrative cuts. Stage 0 uses the tested vanilla knockback profile with explicit unbreakable and synchronized blocking options. Longer P4-Hacker matchups are weighted three times the other individual scripts inside the 10% scripted share. P4-Hacker is separate from the independently assigned full Protection IV kit.
- Keep 55% current/peer self-play, 20% historical, 5% specialists, 10% scripted and 10% close rehearsal. Non-rehearsal kits independently draw 35% leather/wood, 35% iron/wood, 20% diamond/Sharpness I iron and 10% full P4/Sharpness I diamond. Preserve independent clocks, directional delay and jitter, and the 50% assignment at 30 CPS. Retain every validated action.
- Keep reward based on outcomes. Measure combo and escape frequency, accepted damage per click, low-CPS retention, entry success and forced retreats. Measure airborne pursuit on closing opportunities, and far actions per far decision. Score blocking by prevented damage when the data supports it, and sprint resets by an accepted follow-up sprint hit. Avoid a blanket penalty on clicks, blocks, sneak, jumping or movement. Assess knockback redirection by survival and the next exchange under matched incoming impulses.
- Review after 30M additional decisions per lineage on a larger fixed, mirrored development panel against the initializer, A223/B223, P4, Max, Fixed and re-entry and interception specialists. Working evaluations use separate seeds and report W/L/draw/timeouts/cuts. Move to platforms, then bridges, ledges and irregular ground only after the manual gates and demonstrated recovery and retention. Preserve the sealed promotion holdout.

Run this **without** `--execute` to inspect the exact inputs and config. After review, add `--execute` for a detached run. Reserve a fresh output directory for each execution.

```sh
cd "$HOME/Desktop/Bedwars AI/SwordBot-terrain-fall"
PY=../SwordBot/out/rl-venv/bin/python
ART=../SwordBot-native-tracker/out
RUN=out/next-combat-stage0

"$PY" -B -m learning.resident_league_v2 \
  "$ART/sustained-v2-native-overnight-20261230-b" "$RUN" \
  --artifact-root ../SwordBot-native-tracker \
  --resident-source "$ART/resident-hypixel-overnight" --resident-cuts 8320 16704 \
  --library out/wave-terrain-abi12.so --profile vanilla \
  --terrain-stage 0 --terrain-radius 2 --terrain-limit 1800 \
  --enchanted-kits --p4-script-weight 3 --terrain-panel \
  --unbreakable-equipment --synchronize-blocking \
  --width 1536 --length 32 --workers 6 --threads 4 \
  --eval-seed 2051864000 --eval-pairs 2 --eval-every 192 --checkpoint-every 64 \
  --decisions 30001152 --seconds 5400
```

For detached execution after approval, prefix that Python command with `nohup caffeinate -i` and append `--execute > "$RUN.launch.log" 2>&1 &`. From this worktree, monitor and stop with:

```sh
"$PY" -B -m learning.resident_progress "$RUN" --watch 15
cat "$RUN/pid"
tail -f "$RUN/progress.jsonl"
touch "$RUN/STOP"
```

The STOP file and wall-time cap trigger a final atomic checkpoint. An in-progress rollout/update may finish first. The first sharded preflight with these rules matched a single native pool against two shards across 28 administrative cuts, with maximum cross-shard likelihood difference 4.77e-6, and exact restored optimizer updates on the same fragment.

At a width of 1,536, the Stage 0 benchmark measured **46.5k server ticks/s and 45.9k learner decisions/s** median across four collection-plus-PPO updates. Collection took 0.464 s and PPO 0.610 s median, with parent peak 1,048 MiB and a 2.44 s cold pool start. A separate four-update Stage 3 probe measured 52.4k server ticks/s and 51.1k learner decisions/s, with parent peak 845 MiB. These short probes use A-q2 with its same-cut B-q2 peer, different arena assignments, and no evaluation time. The continuation preflight used the requested B-final peer. The 30M-per-lineage milestone needs approximately 22 active minutes at that rate. Allow about an hour including the Python working evaluations and checkpointing. The 90-minute administrative job cap bounds the run. Sustained performance and time for the long evaluation cells remain unmeasured. No sustained run was launched.
