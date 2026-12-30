# Setup (macOS, Apple Silicon)

## Needed
Java 8 JDK, Java 17 JDK, Git, a 1.8.9 client that loads Forge mods for the bot (OneClient works),
a second client on a different account for you (Lunar works).

## Build
    bash build.sh
Makes `out/recorder-only.jar` (cannot control anything) and `out/bot-and-recorder.jar`.
Put only ONE of them in a client's mods folder, and remove older examplemod jars.

## OneClient (bot, alt account)
Profile "1.8.9 Fabric" (Ornithe; its ForgeCompat mod loads our Forge jar). Drag the jar into that profile's
`mods` folder. In Controls: set Keyframe "Skip highlight" to NONE (clashes with N). Disable the dynamic-fps mod,
or bind "Disable Dynamic FPS" to a free key and press it once.

## Server
    bash server.sh
Local vanilla 1.8.9, flat world, port 25565. `stop` shuts it down. Join both clients to `localhost`.

## Server console: once
    gamerule naturalRegeneration false
    gamerule keepInventory true
    gamerule doDaylightCycle false
    gamerule doMobSpawning false
    time set 6000

## Server console: before every round
    tp @a -443.5 4 -618.5
    replaceitem entity @a slot.hotbar.0 minecraft:diamond_sword
    replaceitem entity @a slot.armor.head minecraft:diamond_helmet
    replaceitem entity @a slot.armor.chest minecraft:diamond_chestplate
    replaceitem entity @a slot.armor.legs minecraft:diamond_leggings
    replaceitem entity @a slot.armor.feet minecraft:diamond_boots
    effect @a minecraft:instant_health 1 10 true
    effect @a minecraft:saturation 1000000 0 true
(The tp coordinates are the spawn of the world first generated; change them for a new world.)

## Keys
- N: opponent (Easy, Medium, Hard, Max, Fixed rule; starts at Medium). Fixed rule is intended for body-yaw clients and flat-ground localhost comparisons.
- B: bot on/off (localhost only)
- J: recording on/off (files in the profile's `combat-recordings/`)

## Knockback summary
    python3 knockback.py <path to combat-recordings>

## Human vs. Fixed rule

With both games closed and the old server stopped, run:

```sh
python3 -B -m diagnostics.fixed_duel --launch
```

This builds and installs the bot plus recorder in OneClient's **1.8.9 Fabric** profile and the passive recorder in Lunar's **1.8.9 Forge** profile. It backs up replaced SwordBot JARs, checks that each profile has exactly one matching active JAR, requests launch on both clients, and opens a Terminal console for the traced server on `127.0.0.1:25565`. For just the deployment, omit `--launch`. If Lunar stays closed or at the launcher, open its 1.8.9 Forge game manually.

1. Join `127.0.0.1:25565` on both accounts. Keep the bot off during setup. Set Survival, equip both with an unenchanted diamond sword and full diamond armor, then heal and select the sword. The console commands above set the common rules and equipment. Use both players' in-game names for positioning. Replace `Human` and `Bot` below.

   ```text
   gamemode 0 @a
   tp Human -443.5 4 -618.5 0 0
   tp Bot -443.5 4 -610.5 180 0
   ```

2. Press **J** on Lunar and on OneClient. Check each shows **Recording to …**. In OneClient press **N** until chat shows **Fixed rule (body-yaw clients)**. Starting at Medium that takes three presses.
3. Press **B** on OneClient, then switch directly to Lunar with **Command+Tab**. Leave OneClient in gameplay. An Escape menu makes the bot release its controls. Fight one round, with no gear changes or healing mid-fight.
4. Stop each recording with **J** while it is active. If a death or respawn already stopped the file, keep it and avoid accidentally starting another. Stop the OneClient bot with **B**, then type `stop` in the server console when done. Save the two displayed client filenames and the `recordings/duel.*/server.jsonl` path printed at startup. Keep all raw captures locally.

Later, close both games and use `python3 -B -m diagnostics.click_burst deploy --launch` to restore the lab JARs for automated experiments.

### Managed rounds from Lunar

After saving the current session, close both games and type `stop` in the old server console. The round-aware command and markers require one reload of the client JARs and diagnostic server. Use the actual Lunar and OneClient Minecraft account names in this order:

```sh
python3 -B -m diagnostics.fixed_duel --launch --rounds HUMAN_ACCOUNT BOT_ACCOUNT
```

Join `127.0.0.1:25565` on both accounts. Leave OneClient in gameplay and stay in Lunar. The human account can enter:

| Command | Action |
|---|---|
| `/round start` | Start a round using the previous settings. Defaults are 8 blocks and Fixed. |
| `/round start 6 fixed` | Start at 6 blocks. Scripted opponents include `fixed`, `easy`, `medium`, `hard`, `max`, and `p4`. Distance accepts 1.5–24 blocks. |
| `/round reset` | End any current round without scoring it and start again at the same settings. |
| `/round status` | Show the phase, settings, score and last round's result. |
| `/round stop` | Disable managed play, close the two recordings and restore the original PvP and gamerule settings. Keeps the server open. |

The manager requires exactly the two configured loopback players in the Overworld. It uses the established flat arena, Survival, slot 1, and fresh unenchanted diamond sword and armor. It heals and resets the players, puts them at the start again when the 100-server-tick countdown ends, and enables the chosen bot at **Fight**. You can move during the countdown. The server repositions both players at **Fight** and enables PvP then. A death records the result and respawns the player automatically. A reset, disconnect, or normal server shutdown ends any unfinished round without scoring it. Score counters last for the server run. The trace preserves measured duration and both players' health at the end.

Both recorders start automatically if needed, keep writing across rounds when the channel and world remain usable, and create a new file with a `round_resume` marker if a managed capture is interrupted. Existing files stay in place. Use the session and round IDs to join `round_ready`, `round_start`, `round_end`, and `round_stop` markers across both clients and the server trace. Pressing **J** during managed play interrupts that file and recording resumes automatically. Use `/round stop` before closing the games to flush the final client markers. If a client has already disconnected, use the server trace for its terminal marker.

### PracticeHacker (P4) rounds

P4 is an opt-in scripted opponent for controlled offline simulation and the localhost round manager. The adapter uses client-visible positions and the opponent's hurt animation. It keeps the upstream spacing, randomized direction changes and hops, capped aim, click cooldown, critical window and W-release/repress sequence. Its pre-turn aim gate requests ordinary client attack taps. The game still resolves cached targeting and damage. See the [P4 adaptation and validation notes](PRACTICE-HACKER.md).

Close both games and stop any old server. In the configured rollout worktree, deploy the updated bot to OneClient and the passive recorder to Lunar. Include `--trained` to keep the frozen V3/V4 rounds available in the same installation.

```sh
cd "$HOME/Desktop/Bedwars AI/SwordBot-rollout-mp"
printf 'Lunar Minecraft account name: '; read -r HUMAN
printf 'OneClient Minecraft account name: '; read -r BOT
../SwordBot/out/rl-venv/bin/python -B -m diagnostics.fixed_duel --trained --launch --rounds "$HUMAN" "$BOT"
```

Join `127.0.0.1:25565` on both 1.8.9 accounts, with Lunar on its Forge profile. Enter the commands from Lunar. The managed countdown, equipment resets and recordings work as for other opponents.

```text
/round start 8 p4
/round reset
/round start 12 p4
/round status
/round stop
```

### Trained v3 and v4 rounds

Use the same managed launcher with the local Torch environment and `--trained` to bundle
`out/harder-v3/best.pt` and `out/harder-v4/best.pt` into OneClient's bot JAR.
Close both games and stop any old server before running this in the SwordBot repository:

```sh
printf 'Lunar Minecraft account name: '; read -r HUMAN
printf 'OneClient Minecraft account name: '; read -r BOT
out/rl-venv/bin/python -B -m diagnostics.fixed_duel --trained --launch --rounds "$HUMAN" "$BOT"
```

Join `127.0.0.1:25565` on both accounts in 1.8.9. If Lunar opens at its launcher,
select 1.8.9 Forge and launch the game there. Leave OneClient on the gameplay screen.
Switch to Lunar and start rounds there. The manager resets health, equipment and positions,
starts both recorders, then enables the bot after the five-second countdown.

```text
/round start 4 v3-greedy
/round start 4 v3-sampled
/round start 4 v4-greedy
/round start 4 v4-sampled
```

Start within the trained range of **2.6–6 blocks**. Use the same distance for mode
comparisons, and use `/round reset` to repeat a condition. After those trials,
try `/round start 8 v4-sampled`, `/round start 12 v4-sampled`, or
`/round start 16 v4-sampled`. Swap in any of the four policy names.
Use `/round status` for results and `/round stop` to flush the client recordings.
Then type `stop` in the server console to close the server trace. Note both client
recording paths from chat and the `recordings/duel.*/server.jsonl` path from the
server console. Existing files and round markers are preserved.

The policy runs only for the designated managed bot on the verified loopback connection.
The seven output heads use the checkpoint temperatures. Movement, aim and the one-tap
decision enter the existing client control path without scripted aim or hit overrides.
OneClient records pre-action observations, encoded features, choices and the sampled
uniform draws as `policy_decision` alongside the normal ticks and packets. To audit a new
round beginning with its recorded history reset, run:

```sh
out/rl-venv/bin/python -B -m diagnostics.trained_policy "/path/to/oneclient-recording.jsonl"
```

The Java and Torch parity test replays recorded OneClient state from 27 earlier managed
rounds through both policies and both modes. All 10,800 head-choice vectors matched,
with maximum feature difference below 0.00000011 and logit difference below 0.0000024.
Sampling uses matched uniform draws and each policy's categorical probabilities. Java
does not reproduce the PyTorch random-number stream. These are recording-replay and
server integration checks. Use the audit command on the first v3/v4 live recordings
to verify the pre-action capture also matches Python.

```sh
PYTHONPATH=. out/rl-venv/bin/python -B tests/trained_policy_parity.py
```

Checkpoint export reads the MLP widths from the tensors. The 38-feature policies
use the original mouse bins. A future 40-feature model can declare
`live_schema.features = "core38-own-rtt-opponent-rtt"`, explicit `yaw_counts` and
`pitch_counts`, and positive `yaw_divisor`, `pitch_divisor`, and `ping_divisor`.
This schema uses both tab-list RTT estimates in the appended inputs, with zero
for an unavailable estimate. Verify the actual future checkpoint's feature order
and normalization before bundling it.

Run the optional server integration check with `python3 -B tests/fixed_rounds_local.py`. It uses a disposable vanilla world and a separate loopback port.

### Sustained V2 rounds

Use the 39M checkpoint of lineage 164113 (`v2a`) and the final checkpoint of lineage 168307
(`v2b`). See the [offline comparison](SUSTAINED-V2-RESULTS.md) for selection and full results.
Close both games and any previous local test server. In Terminal run:

```zsh
cd "$HOME/Desktop/Bedwars AI/SwordBot-native-tracker"
PY=../SwordBot/out/rl-venv/bin/python
S=../SwordBot-rollout-mp/out/sustained-v2-20261229-152403
A="$S/v2-164113-039002826.pt"
B="$S/v2-168307-039999733.pt"
printf 'Lunar Minecraft account name: '; read -r HUMAN
printf 'OneClient Minecraft account name: '; read -r BOT
"$PY" -B -m diagnostics.fixed_duel --sustained "$A" "$B" --launch --rounds "$HUMAN" "$BOT"
```

For the direct baseline, join `127.0.0.1:25565` on both clients. Select Lunar 1.8.9 Forge
if the launcher opens at profile selection. Enter the following from Lunar:

```text
/round start 4 v2a-greedy 90
/round reset
/round start 4 v2a-sampled 90
/round start 10 v2b-greedy 120
/round start 16 v2b-sampled 120
/round start 16 v2a-sampled 0
/round status
/round stop
```

The last argument is an optional server-tick limit in seconds (0 leaves fights open until
death or a manual stop). A limit records `administrative_limit` and `truncated` and keeps
the score unchanged. Resets repeat the previous setup. Keep toggle sprint and the chosen
loadout consistent across runs. The manager presently uses unenchanted full diamond and
diamond swords. Both clients use continuous recordings across rounds.

For asymmetric latency, run the following in a second Terminal in the same worktree while
the managed server is listening. Arguments are outgoing then incoming milliseconds for each player.

```zsh
../SwordBot/out/rl-venv/bin/python -B -m diagnostics.round_latency --human 5 15 --bot 35 65
```

Reconnect Lunar to `127.0.0.1:25566` and OneClient to `127.0.0.1:25567`, then use the same
round commands. This adds nominal transport RTT of 20 and 100 ms respectively. The proxy
preserves byte order and uses fixed per-direction delays. Server processing and client tick
delays are additional. The headless status smoke measured roughly 5 ms direct, 24 ms on the human listener and 104 ms on the bot listener. Stop the proxy with Control-C after disconnecting both clients.

V2 inference runs inside the designated bot client and queues key inputs through Minecraft.
Private client cooldown counters use the locally checked MCP/SRG and OneClient names.
The Java fixture agrees with Python on the selected checkpoints over 445 simulated
observations and decisions (maximum feature difference zero and maximum logit difference
1.91e−6). The live mapping, packet-application timestamps, opponent observations and
resulting human matchups still need a managed capture. To verify Python inference from
the exact feature rows recorded by OneClient, use the checkpoint paths from the launch step:

```zsh
"$PY" -B -m diagnostics.sustained_policy --replay /path/to/oneclient-recording.jsonl "$A" "$B"
```

The locally bundled `out/sustained-v2-bot.jar` contains both actors. The launcher rebuilds
and bundles them from the paths supplied. Round recordings and checkpoints stay local.
