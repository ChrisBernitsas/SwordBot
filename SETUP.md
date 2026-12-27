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
