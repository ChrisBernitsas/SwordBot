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
| `/round start 6 fixed` | Start at 6 blocks. Opponents are `fixed`, `easy`, `medium`, `hard`, and `max`. Distance accepts 1.5–24 blocks. |
| `/round reset` | End any current round without scoring it and start again at the same settings. |
| `/round status` | Show the phase, settings, score and last round's result. |
| `/round stop` | Disable managed play, close the two recordings and restore the original PvP and gamerule settings. Keeps the server open. |

The manager requires exactly the two configured loopback players in the Overworld. It uses the established flat arena, Survival, slot 1, and fresh unenchanted diamond sword and armor. It heals and resets the players, puts them at the start again when the 100-server-tick countdown ends, and enables the chosen bot at **Fight**. You can move during the countdown. The server repositions both players at **Fight** and enables PvP then. A death records the result and respawns the player automatically. A reset, disconnect, or normal server shutdown ends any unfinished round without scoring it. Score counters last for the server run. The trace preserves measured duration and both players' health at the end.

Both recorders start automatically if needed, keep writing across rounds when the channel and world remain usable, and create a new file with a `round_resume` marker if a managed capture is interrupted. Existing files stay in place. Use the session and round IDs to join `round_ready`, `round_start`, `round_end`, and `round_stop` markers across both clients and the server trace. Pressing **J** during managed play interrupts that file and recording resumes automatically. Use `/round stop` before closing the games to flush the final client markers. If a client has already disconnected, use the server trace for its terminal marker.

Run the optional server integration check with `python3 -B tests/fixed_rounds_local.py`. It uses a disposable vanilla world and a separate loopback port.
