# SwordBot: Minecraft 1.8.9 PvP bot (project handoff)

Handoff written 2026-12-25 from a planning and build session between Christopher (the user) and Claude.

## 1. Goal
- Build the strongest possible 1.8.9 **sword duel** bot: flat ground, no blocks, one opponent.
- "Legit but superhuman": no hacks (no reach, velocity, hitbox or packet changes; only key/mouse style input and
  only information a player's client has), but reactions and timing may exceed a human's.
- Later (not now): top-bridge PvP, then blocks, then Bedwars (blocks, shears, gapples, fireballs, TNT, beds).

## 2. How the user likes to work
Step by step, wants to understand why before building, short plain answers, uses the tools they already have.

## 3. Current state (read this first)
| Piece | State |
|---|---|
| Scripted bot | Built on the user's Mac, loaded in OneClient, fought the user. User: **Max is pretty good; only Max** |
| Local server | Running vanilla 1.8.9, both accounts can join localhost |
| Recorder (`src/Recorder.java`) | Just written. Only type-checked against hand-made stubs. **Never compiled against real Minecraft/Forge or run** |
| `knockback.py` | Passes a synthetic test only |
| Simulator, training | Not started |

**Immediate next steps**
1. `bash build.sh`; fix any compile errors in Recorder.java.
2. Replace the old `examplemod-1.0.0.jar` with `out/bot-and-recorder.jar`.
3. Bot OFF, J on the alt, main punches it while it stands still: ~20 normal and ~20 sprint hits, spaced out.
4. `python3 knockback.py <combat-recordings>`. Vanilla expectation for a standing target (from memory of the
   1.8.9 code, verify): normal ~0.40 horizontal / ~0.36 vertical; sprint ~0.90 / ~0.46.
5. Start the simulator and replay recordings through it.

## 4. Environment
- MacBook Pro, Apple M4 Pro, 24 GB, macOS, arm64.
- Java: Zulu 8 (x86_64, 1.8.0_502), an Oracle arm64 1.8 browser-plugin JRE (server.sh currently picks this one and
  works), Zulu 17 (used to run Gradle). Git 2.50.
- Project folder on the Mac: `~/Downloads/swordbot`.
- Bot client: OneClient, profile "1.8.9 Fabric" (Ornithe), alt account. User's client: Lunar, main account.
- Build: the `lineargraph/Forge1.8.9Template` repo (architectury loom), cloned into `template/` by build.sh.
  Mod id/jar name default to `examplemod`; our classes use `@Mod` ids `swordbot` and `combatrecorder`.
- OneClient loads the Forge jar through Polyfrost's `ForgeCompat` mod (github.com/Polyfrost/ForgeCompat), which remaps
  SRG names and supports the tick event, key event and keybind registration. It skips blacklisted mods.
  It does not implement all of Forge, so check ForgeCompat before using a new Forge API.
- The official Mojang launcher failed to update and the Forge installer link errored; that route was dropped.

## 5. Files
- `src/BotBrain.java`: decision logic, no Minecraft imports, unit-testable
- `src/SwordBot.java`: Forge glue (reads state, presses keys, turns)
- `src/Recorder.java`: passive per-tick and packet logger (JSON lines)
- `knockback.py`: knockback/explosion summary from recordings
- `build.sh`, `server.sh`, `test.sh`, `tests/`, `SETUP.md`

## 6. Scripted bot behaviour
| Level | Reaction delay (opponent position) | Max turn deg/tick (yaw/pitch) | Aim noise (blocks) | W-tap | Strafe | Jump reset |
|---|---|---|---|---|---|---|
| Easy | 4 ticks | 12/8 | 0.25 | no | no | no |
| Medium | 2 | 25/15 | 0.12 | yes | yes | no |
| Hard | 1 | 40/25 | 0.05 | yes | yes | yes |
| Max | 0 | 60/40 | 0 | yes | yes | yes |

- Aims at body centre (height clamped to own eye level), turns in mouse-sensitivity steps.
- Clicks only if the ray hits the hitbox (+0.1 border) within 3.0, target hurtTime <= 1, at least 2 ticks apart.
  One tap per click (`KeyBinding.onTick`), button never held.
- Hit test uses `rotationYawHead` (vanilla 1.8 hit detection lags yaw by one tick) and current pitch.
- W-tap: releases W for the tick of the hit. Jump reset: jumps when own hurtTime == maxHurtTime and on ground.
- Strafe: random direction every 6-17 ticks within 5 blocks.
- Sets `pauseOnLostFocus=false` while on; auto-respawns; runs only on singleplayer/localhost/127.0.0.1.

**Known gaps:** no spacing, hit selecting, block-hit, counter-strafe or adaptation; no edge awareness (will walk into
the void); click rule ignores ping; reaction delay applies only to opponent position, not to hurt timers.

## 7. 1.8.9 mechanics that matter
- A target normally takes a new hit every 10 ticks (hurt-resistance window), so CPS matters much less than timing.
- Miss penalty: a miss sets a 10-tick counter, but it **resets on any tick where attack isn't held**
  (`sendClickBlockToController(false)`). The user noticed this in game; an earlier claim of a flat 10-tick lockout
  was wrong.
- Holding sprint through a hit desyncs sprint with the server (MC-69459), so W-tap/S-tap/block-hit is needed.
- Jump reset reduces knockback taken. Crits work while sprinting. Sword block reduces damage.
- Knockback is applied by the server; movement is client-side; hits are aimed using the delayed view of the opponent.
- KB redirection should emerge if knockback and air movement are simulated correctly.

## 8. Plan for the trained bot
### Simulator (most important)
- Python, vectorised, flat ground only at first; give it a block-grid interface from the start.
- Port 1.8.9 movement, sprinting, collision, reach/hit detection, hurt window, knockback, damage/armour, latency.
- Validate tick by tick against recordings and the real server. Model only what affects the fight.
- Randomise knockback (and later explosion) strengths so the policy doesn't depend on exact values.

### Ping
Per player, random each match, with jitter (e.g. 0-150 ms): delayed view of the opponent, delayed hit
registration, delayed knockback. Bot observes estimated pings and its own recent actions.
For live tests, write a small TCP delay proxy between a client and the local server (not written yet; SwordBot
accepts `localhost:<port>`).

### Policy
- Observations: relative position/velocity, both yaws/pitches, ground/sprint/swing state, health, hurt timer, ping,
  recent own actions.
- Actions at 20 Hz: W/S, A/D, jump, sprint, attack, block, mouse yaw/pitch. Keep the turn-speed cap and mouse steps.
- Small MLP + GRU (~231k params in prior art) to start. Leave block inputs/actions present but disabled, so later
  training can continue the same network instead of transplanting weights.
- Techniques aren't named or hard-coded; let training decide when W-tap, hit select etc. pay off.

### Training
PPO self-play; league of current self, past snapshots, scripted bots (including aggressive ones) and exploiters.
Reward mainly winning, small early damage-difference shaping that fades. Time limit with timeout bad for both, and
watch round length and hits/minute, to prevent both sides learning to wait forever.

### Later options
Short lookahead search; imitation opponents from recorded human fights.

### Evaluation
Elo against frozen versions in sim, then 100+ live rounds against strong players at equal ping; if sim wins don't
transfer, fix the simulator first.

### Why not just speed up a real server
~99B steps (prior art) is ~157 years at 20 tps for one duel; even 1000x total speedup is ~57 days. That project's
simulator produces that many steps in about 11 hours (simulation only). M4 Pro is slower than its M4 Max.
231k params is ~1 MB and trains on the laptop; 57.2M (~230 MB) would want a real GPU.

## 9. Bedwars extension (later)
Adds nearby-block grid, inventory, hotbar/place/break/use actions, block collision, explosions, tool speeds,
potions/gapples, shop and generators; high-level policy choosing goals over skill policies (sword, bridging, bed
breaking, fireball). Difficulty: single skills doable; full 1v1 very hard; full teams vs top players is
research-lab scale. Top-bridge sword bot first, then blocks.

## 10. Hypixel
- The user relayed this message from Hypixel (not independently verified):
  > "You are free to build your Bedwars bot on hypixel.net with scripts or however you would like. Our anticheat
  > won't distinguish it from other accounts so if it isn't within our anticheat bounds it may get banned and that's
  > up to you. Feel free to develop it on our server as it's a neat project."
- Public rules say to avoid automated macros and treat unlisted mods as disallowed
  (support.hypixel.net/hc/en-us/articles/6472550754962). Keep a copy of the permission.
- Plan: use only `recorder-only.jar` there, on the alt, in `/duel`s between the user's own accounts, to measure
  knockback (standing, sprint hits, airborne). Bedwars values may differ from Duels; fireball values need Bedwars.
  Replay Mod (on the allowed list) is an alternative source of received knockback.
- Design decision in this session: the control bot stays localhost-only; the Hypixel build has no control code.

## 11. Recorder format
JSON lines. `start` (own entity id, server), `tick` (ping, keys, own state, motion, health, fall distance, others
within 16 blocks), and packet events `velocity`, `explosion`, `hurt`, `attack`, `action` (sprint/sneak changes).
No player names are stored. It can't see the opponent's key presses; crits and damage must be inferred.

Caveats: the "attacker sprinting" grouping in knockback.py reads the last tick's flag of the nearest player and can
be wrong; velocity packets also follow non-player damage; potions, held item and enchantments aren't recorded;
the packet tap reads world state from the network thread.

## 12. Prior art
- github.com/robbiebusinessacc/rl-mc-pvp-bot: 1.8 sword bot, NumPy sim (2.44M env-steps/s, position RMSE 0.007
  blocks), 231k-param GRU policy, ~99B steps on one M4 Max, reads screen. No published human win rates.
- github.com/zeyadhost/TenetOne: 1.8.9 sim checked against server classes, PPO league, latency modelling, 150 ms
  humanisation layer, 57.2M params. No published human win rates.
- github.com/AngelFireLA/MinecraftRL: tick-synchronised Forge 1.8.9 RL environment.
Check licences before reusing code.

## 13. Background that started this
The user shared a transcript of a YouTube video (youtube.com/watch?v=eza59HY3kI0) about an AI sword bot on a newer
(1.9+ style) version that beat strong players, trained in simulation, adapting over a few minutes, with about 150 ms
reaction time. Claims are the video's own. Its cooldown-based crit timing doesn't apply to 1.8.
A friend of the user raised: how to handle different ping ranges, how to simulate Hypixel physics, and whether
self-play could stall (both sides waiting). Sections 8 and 10 answer these.

This is not Mineflayer: the bot is a mod inside a real game client.

---

# All project files

## File: SETUP.md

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
- N: difficulty (Easy, Medium, Hard, Max; starts at Medium)
- B: bot on/off (localhost only)
- J: recording on/off (files in the profile's `combat-recordings/`)

## Knockback summary
    python3 knockback.py <path to combat-recordings>

## File: src/BotBrain.java

```java
package com.example;

import java.util.ArrayDeque;
import java.util.Random;

/** Decision logic only. No Minecraft imports, so it can be tested on its own. */
public class BotBrain {

    public static class Level {
        final String name;
        final int delayTicks;      // how old the bot's view of you is
        final float maxYaw;        // fastest turn, degrees per tick
        final float maxPitch;
        final double noise;        // aim error, blocks
        final boolean wtap, jumpReset, strafe;
        Level(String name, int delay, float yaw, float pitch, double noise,
              boolean wtap, boolean jumpReset, boolean strafe) {
            this.name = name; this.delayTicks = delay; this.maxYaw = yaw; this.maxPitch = pitch;
            this.noise = noise; this.wtap = wtap; this.jumpReset = jumpReset; this.strafe = strafe;
        }
    }

    public static final Level[] LEVELS = {
        new Level("Easy",   4, 12f,  8f, 0.25, false, false, false),
        new Level("Medium", 2, 25f, 15f, 0.12, true,  false, true),
        new Level("Hard",   1, 40f, 25f, 0.05, true,  true,  true),
        new Level("Max",    0, 60f, 40f, 0.00, true,  true,  true),
    };

    /** Positions are feet positions, as the client sees them. */
    public static class View {
        public double x, y, z, eyeHeight = 1.62;
        public float yaw, pitch;
        public float lookYaw;      // yaw 1.8 uses for hit detection (one tick behind)
        public boolean onGround;
        public int hurtTime, maxHurtTime = 10;
        public double tx, ty, tz;
        public int targetHurtTime;
    }

    public static class Action {
        public float yawDelta, pitchDelta;
        public boolean forward, back, left, right, jump, sprint, attack;
    }

    static final double REACH = 3.0;

    private final Random random;
    private final ArrayDeque<double[]> history = new ArrayDeque<double[]>();
    private Level level = LEVELS[1];
    private int strafeDir = 1, strafeTicks = 0, sinceClick = 100;
    private double noiseX, noiseY, noiseZ;

    public BotBrain(long seed) { random = new Random(seed); }
    public Level level() { return level; }
    public void nextLevel() {
        for (int i = 0; i < LEVELS.length; i++) {
            if (LEVELS[i] == level) { level = LEVELS[(i + 1) % LEVELS.length]; return; }
        }
    }
    public void setLevel(int i) { level = LEVELS[i]; }
    public void reset() { history.clear(); sinceClick = 100; }

    public Action tick(View v) {
        Action a = new Action();
        sinceClick++;

        // Reaction delay: act on where the opponent was delayTicks ago.
        history.addLast(new double[] {v.tx, v.ty, v.tz});
        while (history.size() > level.delayTicks + 1) history.removeFirst();
        double[] seen = history.peekFirst();

        if (strafeTicks-- <= 0) {
            strafeTicks = 6 + random.nextInt(12);
            strafeDir = random.nextBoolean() ? 1 : -1;
            noiseX = random.nextGaussian() * level.noise;
            noiseY = random.nextGaussian() * level.noise;
            noiseZ = random.nextGaussian() * level.noise;
        }

        // Aim: centre of the body horizontally, nearest comfortable height vertically.
        double eyeY = v.y + v.eyeHeight;
        double aimX = seen[0] + noiseX;
        double aimY = clamp(eyeY, seen[1] + 0.4, seen[1] + 1.5) + noiseY;
        double aimZ = seen[2] + noiseZ;
        double dx = aimX - v.x, dy = aimY - eyeY, dz = aimZ - v.z;
        double flat = Math.sqrt(dx * dx + dz * dz);
        float wantYaw = (float) Math.toDegrees(Math.atan2(dz, dx)) - 90f;
        float wantPitch = (float) -Math.toDegrees(Math.atan2(dy, flat));
        a.yawDelta = (float) clamp(wrap(wantYaw - v.yaw), -level.maxYaw, level.maxYaw);
        a.pitchDelta = (float) clamp(wantPitch - v.pitch, -level.maxPitch, level.maxPitch);

        // Click only if the crosshair will be on the real hitbox, so the bot never misses on purpose.
        double hit = rayDistance(v.x, eyeY, v.z, v.lookYaw, v.pitch + a.pitchDelta,
                                 v.tx, v.ty, v.tz);
        boolean canDamage = v.targetHurtTime <= 1; // red flash is nearly over
        if (hit >= 0 && hit <= REACH && canDamage && sinceClick >= 2) {
            a.attack = true;
            sinceClick = 0;
        }

        double distance = Math.sqrt((v.tx - v.x) * (v.tx - v.x) + (v.tz - v.z) * (v.tz - v.z));
        a.sprint = true;
        // W-tap: let go of W for the tick of the hit so sprint restarts for the next one.
        a.forward = !(level.wtap && a.attack);
        if (level.strafe && distance < 5.0) {
            if (strafeDir > 0) a.right = true; else a.left = true;
        }
        // Jump reset on the tick the hit arrives.
        a.jump = level.jumpReset && v.hurtTime > 0 && v.hurtTime == v.maxHurtTime && v.onGround;
        return a;
    }

    /** Distance along the look ray to a player hitbox (0.1 border as in 1.8), or -1 for a miss. */
    static double rayDistance(double ox, double oy, double oz, float yaw, float pitch,
                              double tx, double ty, double tz) {
        double yr = Math.toRadians(yaw), pr = Math.toRadians(pitch);
        double[] dir = {-Math.sin(yr) * Math.cos(pr), -Math.sin(pr), Math.cos(yr) * Math.cos(pr)};
        double[] o = {ox, oy, oz};
        double[] min = {tx - 0.4, ty - 0.1, tz - 0.4};
        double[] max = {tx + 0.4, ty + 1.9, tz + 0.4};
        double near = 0, far = Double.MAX_VALUE;
        for (int i = 0; i < 3; i++) {
            if (Math.abs(dir[i]) < 1e-9) {
                if (o[i] < min[i] || o[i] > max[i]) return -1;
                continue;
            }
            double t1 = (min[i] - o[i]) / dir[i], t2 = (max[i] - o[i]) / dir[i];
            near = Math.max(near, Math.min(t1, t2));
            far = Math.min(far, Math.max(t1, t2));
            if (near > far) return -1;
        }
        return near;
    }

    static double clamp(double v, double lo, double hi) { return v < lo ? lo : v > hi ? hi : v; }
    static float wrap(float deg) {
        deg %= 360f;
        if (deg >= 180f) deg -= 360f;
        if (deg < -180f) deg += 360f;
        return deg;
    }
}
```

## File: src/SwordBot.java

```java
package com.example;

import net.minecraft.client.Minecraft;
import net.minecraft.client.entity.EntityPlayerSP;
import net.minecraft.client.gui.GuiGameOver;
import net.minecraft.client.settings.GameSettings;
import net.minecraft.client.settings.KeyBinding;
import net.minecraft.entity.player.EntityPlayer;
import net.minecraft.util.ChatComponentText;
import net.minecraftforge.common.MinecraftForge;
import net.minecraftforge.fml.client.registry.ClientRegistry;
import net.minecraftforge.fml.common.Mod;
import net.minecraftforge.fml.common.event.FMLInitializationEvent;
import net.minecraftforge.fml.common.eventhandler.SubscribeEvent;
import net.minecraftforge.fml.common.gameevent.InputEvent;
import net.minecraftforge.fml.common.gameevent.TickEvent;
import org.lwjgl.input.Keyboard;

@Mod(modid = "swordbot", version = "0.1", clientSideOnly = true)
public class SwordBot {

    private final Minecraft mc = Minecraft.getMinecraft();
    private final BotBrain brain = new BotBrain(System.nanoTime());
    private final KeyBinding toggleKey = new KeyBinding("Toggle sword bot", Keyboard.KEY_B, "SwordBot");
    private final KeyBinding levelKey = new KeyBinding("Bot difficulty", Keyboard.KEY_N, "SwordBot");
    private boolean enabled = false;
    private boolean oldPause = true;

    @Mod.EventHandler
    public void init(FMLInitializationEvent event) {
        ClientRegistry.registerKeyBinding(toggleKey);
        ClientRegistry.registerKeyBinding(levelKey);
        MinecraftForge.EVENT_BUS.register(this);
    }

    @SubscribeEvent
    public void onKey(InputEvent.KeyInputEvent event) {
        if (toggleKey.isPressed()) {
            if (enabled) {
                disable("Bot off");
            } else if (!isLocal()) {
                say("Bot only runs on a local server (localhost)");
            } else {
                enabled = true;
                brain.reset();
                // Keep running while you are using the other window.
                oldPause = mc.gameSettings.pauseOnLostFocus;
                mc.gameSettings.pauseOnLostFocus = false;
                say("Bot on: " + brain.level().name);
            }
        }
        if (levelKey.isPressed()) {
            brain.nextLevel();
            say("Difficulty: " + brain.level().name);
        }
    }

    @SubscribeEvent
    public void onTick(TickEvent.ClientTickEvent event) {
        if (event.phase != TickEvent.Phase.START || !enabled) return;
        EntityPlayerSP me = mc.thePlayer;
        if (me == null || mc.theWorld == null || !isLocal()) {
            disable(null);
            return;
        }
        if (mc.currentScreen instanceof GuiGameOver) {
            me.respawnPlayer();
            mc.displayGuiScreen(null);
            brain.reset();
            return;
        }
        EntityPlayer target = nearest(me);
        if (mc.currentScreen != null || target == null) {
            releaseAll();
            brain.reset();
            return;
        }

        BotBrain.View v = new BotBrain.View();
        v.x = me.posX; v.y = me.posY; v.z = me.posZ;
        v.eyeHeight = me.getEyeHeight();
        v.yaw = me.rotationYaw; v.pitch = me.rotationPitch;
        v.lookYaw = me.rotationYawHead;
        v.onGround = me.onGround;
        v.hurtTime = me.hurtTime; v.maxHurtTime = me.maxHurtTime;
        v.tx = target.posX; v.ty = target.posY; v.tz = target.posZ;
        v.targetHurtTime = target.hurtTime;

        BotBrain.Action a = brain.tick(v);
        turn(me, a.yawDelta, a.pitchDelta);

        GameSettings keys = mc.gameSettings;
        hold(keys.keyBindForward, a.forward);
        hold(keys.keyBindBack, a.back);
        hold(keys.keyBindLeft, a.left);
        hold(keys.keyBindRight, a.right);
        hold(keys.keyBindJump, a.jump);
        hold(keys.keyBindSprint, a.sprint);
        // One normal click, released straight away. The game does the hit detection.
        if (a.attack) KeyBinding.onTick(keys.keyBindAttack.getKeyCode());
    }

    /** Turns in whole mouse steps at the current sensitivity, like a real mouse. */
    private void turn(EntityPlayerSP me, float yawDelta, float pitchDelta) {
        float f = mc.gameSettings.mouseSensitivity * 0.6f + 0.2f;
        float scale = f * f * f * 8.0f;
        int mouseX = Math.round(yawDelta / (scale * 0.15f));
        int mouseY = Math.round(-pitchDelta / (scale * 0.15f));
        me.setAngles(mouseX * scale, mouseY * scale);
    }

    private EntityPlayer nearest(EntityPlayerSP me) {
        EntityPlayer best = null;
        double bestDistance = 40.0;
        for (EntityPlayer p : mc.theWorld.playerEntities) {
            if (p == me || p.isDead || p.getHealth() <= 0 || p.isInvisible() || p.isSpectator()) continue;
            double d = me.getDistanceToEntity(p);
            if (d < bestDistance) { best = p; bestDistance = d; }
        }
        return best;
    }

    private boolean isLocal() {
        if (mc.isSingleplayer()) return true;
        if (mc.getCurrentServerData() == null) return false;
        String ip = mc.getCurrentServerData().serverIP.toLowerCase().trim();
        String host = ip.split(":")[0];
        return host.equals("localhost") || host.equals("127.0.0.1");
    }

    private void hold(KeyBinding key, boolean down) {
        KeyBinding.setKeyBindState(key.getKeyCode(), down);
    }

    private void releaseAll() {
        GameSettings k = mc.gameSettings;
        for (KeyBinding key : new KeyBinding[] {k.keyBindForward, k.keyBindBack, k.keyBindLeft,
                k.keyBindRight, k.keyBindJump, k.keyBindSprint}) {
            hold(key, false);
        }
    }

    private void disable(String message) {
        enabled = false;
        releaseAll();
        mc.gameSettings.pauseOnLostFocus = oldPause;
        if (message != null) say(message);
    }

    private void say(String text) {
        if (mc.thePlayer != null) mc.thePlayer.addChatMessage(new ChatComponentText("[SwordBot] " + text));
    }
}
```

## File: src/Recorder.java

```java
package com.example;

import java.io.BufferedWriter;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.OutputStreamWriter;
import java.io.Writer;
import java.lang.reflect.Field;
import java.util.Locale;
import java.util.concurrent.ConcurrentLinkedQueue;

import io.netty.channel.Channel;
import io.netty.channel.ChannelDuplexHandler;
import io.netty.channel.ChannelHandlerContext;
import io.netty.channel.ChannelPromise;
import net.minecraft.client.Minecraft;
import net.minecraft.client.entity.EntityPlayerSP;
import net.minecraft.client.network.NetworkPlayerInfo;
import net.minecraft.client.settings.GameSettings;
import net.minecraft.client.settings.KeyBinding;
import net.minecraft.entity.player.EntityPlayer;
import net.minecraft.network.play.client.C02PacketUseEntity;
import net.minecraft.network.play.client.C0BPacketEntityAction;
import net.minecraft.network.play.server.S12PacketEntityVelocity;
import net.minecraft.network.play.server.S19PacketEntityStatus;
import net.minecraft.network.play.server.S27PacketExplosion;
import net.minecraft.util.ChatComponentText;
import net.minecraftforge.common.MinecraftForge;
import net.minecraftforge.fml.client.registry.ClientRegistry;
import net.minecraftforge.fml.common.Mod;
import net.minecraftforge.fml.common.event.FMLInitializationEvent;
import net.minecraftforge.fml.common.eventhandler.SubscribeEvent;
import net.minecraftforge.fml.common.gameevent.InputEvent;
import net.minecraftforge.fml.common.gameevent.TickEvent;
import org.lwjgl.input.Keyboard;

/** Read-only: writes what the client sees to a file. It never presses keys or sends packets. */
@Mod(modid = "combatrecorder", version = "0.1", clientSideOnly = true)
public class Recorder {

    private static final String HANDLER = "combatrecorder";
    private final Minecraft mc = Minecraft.getMinecraft();
    private final KeyBinding key = new KeyBinding("Start/stop recording", Keyboard.KEY_J, "CombatRecorder");
    private final ConcurrentLinkedQueue<String> packets = new ConcurrentLinkedQueue<String>();
    private Writer out;
    private Channel channel;
    private int tick;

    @Mod.EventHandler
    public void init(FMLInitializationEvent event) {
        ClientRegistry.registerKeyBinding(key);
        MinecraftForge.EVENT_BUS.register(this);
    }

    @SubscribeEvent
    public void onKey(InputEvent.KeyInputEvent event) {
        if (!key.isPressed()) return;
        if (out == null) start(); else stop("Recording saved");
    }

    @SubscribeEvent
    public void onTick(TickEvent.ClientTickEvent event) {
        if (event.phase != TickEvent.Phase.END || out == null) return;
        if (mc.thePlayer == null || mc.theWorld == null || !channel.isOpen()) {
            stop(null);
            return;
        }
        try {
            drain();
            writeTick(mc.thePlayer);
            tick++;
        } catch (IOException e) {
            stop("Recording failed: " + e.getMessage());
        }
    }

    private void start() {
        if (mc.thePlayer == null || mc.getNetHandler() == null) return;
        try {
            channel = findChannel(mc.getNetHandler().getNetworkManager());
            File dir = new File(mc.mcDataDir, "combat-recordings");
            dir.mkdirs();
            File file = new File(dir, System.currentTimeMillis() + ".jsonl");
            out = new BufferedWriter(new OutputStreamWriter(new FileOutputStream(file), "UTF-8"));
            packets.clear();
            tick = 0;
            String server = mc.getCurrentServerData() == null ? "singleplayer" : mc.getCurrentServerData().serverIP;
            out.write("{\"type\":\"start\",\"me\":" + mc.thePlayer.getEntityId()
                    + ",\"server\":\"" + server.replace("\\", "").replace("\"", "") + "\"}\n");
            channel.pipeline().addBefore("packet_handler", HANDLER, new Tap());
            say("Recording to " + file.getName());
        } catch (Exception e) {
            stop("Could not start: " + e);
        }
    }

    private void stop(String message) {
        try {
            if (channel != null && channel.pipeline().get(HANDLER) != null) channel.pipeline().remove(HANDLER);
            if (out != null) {
                drain();
                out.close();
            }
        } catch (Exception e) {
            message = "Problem closing recording: " + e.getMessage();
        }
        out = null;
        channel = null;
        if (message != null) say(message);
    }

    /** Found by type so it does not depend on the field's name. */
    private static Channel findChannel(Object networkManager) throws IllegalAccessException {
        for (Field f : networkManager.getClass().getDeclaredFields()) {
            if (Channel.class.isAssignableFrom(f.getType())) {
                f.setAccessible(true);
                return (Channel) f.get(networkManager);
            }
        }
        throw new IllegalStateException("network channel not found");
    }

    /** Copies packet values as they pass, then hands every packet on unchanged. */
    private class Tap extends ChannelDuplexHandler {
        @Override
        public void channelRead(ChannelHandlerContext ctx, Object msg) throws Exception {
            try {
                if (msg instanceof S12PacketEntityVelocity) {
                    S12PacketEntityVelocity p = (S12PacketEntityVelocity) msg;
                    add("velocity", "\"id\":" + p.getEntityID() + ",\"v\":" + vec(p.getMotionX() / 8000.0,
                            p.getMotionY() / 8000.0, p.getMotionZ() / 8000.0));
                } else if (msg instanceof S27PacketExplosion) {
                    S27PacketExplosion p = (S27PacketExplosion) msg;
                    add("explosion", "\"pos\":" + vec(p.getX(), p.getY(), p.getZ()) + ",\"strength\":" + p.getStrength()
                            + ",\"v\":" + vec(p.func_149149_c(), p.func_149144_d(), p.func_149147_e()));
                } else if (msg instanceof S19PacketEntityStatus && mc.theWorld != null) {
                    S19PacketEntityStatus p = (S19PacketEntityStatus) msg;
                    if (p.getOpCode() == 2 && p.getEntity(mc.theWorld) != null) {
                        add("hurt", "\"id\":" + p.getEntity(mc.theWorld).getEntityId());
                    }
                }
            } catch (Exception ignored) {
                // a logging problem must never disturb the connection
            }
            super.channelRead(ctx, msg);
        }

        @Override
        public void write(ChannelHandlerContext ctx, Object msg, ChannelPromise promise) throws Exception {
            try {
                if (msg instanceof C02PacketUseEntity && mc.theWorld != null) {
                    C02PacketUseEntity p = (C02PacketUseEntity) msg;
                    if (p.getAction() == C02PacketUseEntity.Action.ATTACK && p.getEntityFromWorld(mc.theWorld) != null) {
                        add("attack", "\"target\":" + p.getEntityFromWorld(mc.theWorld).getEntityId());
                    }
                } else if (msg instanceof C0BPacketEntityAction) {
                    add("action", "\"action\":\"" + ((C0BPacketEntityAction) msg).getAction() + "\"");
                }
            } catch (Exception ignored) {
            }
            super.write(ctx, msg, promise);
        }
    }

    private void add(String type, String body) {
        packets.add("{\"type\":\"" + type + "\",\"ms\":" + System.currentTimeMillis() + "," + body + "}\n");
    }

    private void drain() throws IOException {
        String line;
        while ((line = packets.poll()) != null) out.write(line);
    }

    private void writeTick(EntityPlayerSP me) throws IOException {
        GameSettings k = mc.gameSettings;
        NetworkPlayerInfo info = mc.getNetHandler().getPlayerInfo(me.getUniqueID());
        StringBuilder s = new StringBuilder();
        s.append("{\"type\":\"tick\",\"tick\":").append(tick)
         .append(",\"ms\":").append(System.currentTimeMillis())
         .append(",\"ping\":").append(info == null ? -1 : info.getResponseTime())
         .append(",\"keys\":{\"w\":").append(k.keyBindForward.isKeyDown())
         .append(",\"s\":").append(k.keyBindBack.isKeyDown())
         .append(",\"a\":").append(k.keyBindLeft.isKeyDown())
         .append(",\"d\":").append(k.keyBindRight.isKeyDown())
         .append(",\"jump\":").append(k.keyBindJump.isKeyDown())
         .append(",\"sprint\":").append(k.keyBindSprint.isKeyDown())
         .append(",\"attack\":").append(k.keyBindAttack.isKeyDown())
         .append(",\"use\":").append(k.keyBindUseItem.isKeyDown())
         .append("},\"me\":").append(player(me))
         .append(",\"motion\":").append(vec(me.motionX, me.motionY, me.motionZ))
         .append(",\"health\":").append(me.getHealth())
         .append(",\"fall\":").append(me.fallDistance)
         .append(",\"others\":[");
        boolean first = true;
        for (EntityPlayer p : mc.theWorld.playerEntities) {
            if (p == me || me.getDistanceToEntity(p) > 16) continue;
            if (!first) s.append(',');
            s.append(player(p));
            first = false;
        }
        out.write(s.append("]}\n").toString());
    }

    /** Numbers only: no player names are stored. */
    private static String player(EntityPlayer p) {
        return "{\"id\":" + p.getEntityId() + ",\"pos\":" + vec(p.posX, p.posY, p.posZ)
                + ",\"yaw\":" + p.rotationYaw + ",\"headYaw\":" + p.rotationYawHead + ",\"pitch\":" + p.rotationPitch
                + ",\"ground\":" + p.onGround + ",\"sprinting\":" + p.isSprinting() + ",\"blocking\":" + p.isBlocking()
                + ",\"swinging\":" + p.isSwingInProgress + ",\"hurt\":" + p.hurtTime + "}";
    }

    private static String vec(double x, double y, double z) {
        return String.format(Locale.ROOT, "[%.5f,%.5f,%.5f]", x, y, z);
    }

    private void say(String text) {
        if (mc.thePlayer != null) mc.thePlayer.addChatMessage(new ChatComponentText("[Recorder] " + text));
    }
}
```

## File: knockback.py

```python
#!/usr/bin/env python3
"""Summarises the knockback and explosion values in recordings. Usage: python3 knockback.py FOLDER_OR_FILES"""
import glob, json, math, os, statistics, sys


def load(path):
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                rows.append(json.loads(line))
            except ValueError:
                pass  # a half-written last line
    return rows


def samples(rows):
    """Yields (group, horizontal, vertical) for every velocity change the server gave the recording player."""
    me, last = None, None
    for r in rows:
        if r["type"] == "start":
            me = r["me"]
        elif r["type"] == "tick":
            last = r
        elif r["type"] in ("velocity", "explosion") and last:
            if r["type"] == "velocity" and r["id"] != me:
                continue
            x, y, z = r["v"]
            if r["type"] == "explosion":
                group = "explosion"
            else:
                mine = last["me"]
                near = min(last["others"], key=lambda o: math.dist(o["pos"], mine["pos"]), default=None)
                group = "hit: me %s, attacker %s" % (
                    "on ground" if mine["ground"] else "in air",
                    "unknown" if near is None else "sprinting" if near["sprinting"] else "not sprinting")
            yield group, math.hypot(x, z), y


def main(args):
    files = []
    for a in args:
        files += glob.glob(os.path.join(a, "*.jsonl")) if os.path.isdir(a) else [a]
    groups = {}
    for path in files:
        rows = load(path)
        server = next((r["server"] for r in rows if r["type"] == "start"), "?")
        for group, h, v in samples(rows):
            groups.setdefault((server, group), []).append((h, v))
    if not groups:
        print("No knockback found in %d file(s)." % len(files))
    for (server, group), values in sorted(groups.items()):
        h, v = zip(*values)
        print("%s | %s | n=%d | horizontal median %.4f (%.4f to %.4f) | vertical median %.4f (%.4f to %.4f)"
              % (server, group, len(values), statistics.median(h), min(h), max(h),
                 statistics.median(v), min(v), max(v)))


if __name__ == "__main__":
    main(sys.argv[1:] or ["."])
```

## File: build.sh

```bash
#!/bin/bash
# Builds two jars into out/. Install only ONE of them in a client at a time.
#   recorder-only.jar     logs fights, cannot control anything (safe to take to other servers)
#   bot-and-recorder.jar  for your local server
set -e
cd "$(dirname "$0")"
[ -d template ] || git clone https://github.com/lineargraph/Forge1.8.9Template.git template
export JAVA_HOME="$(/usr/libexec/java_home -v 17)"
SRC=template/src/main/java/com/example
mkdir -p "$SRC" out

build() { (cd template && ./gradlew clean build); cp template/build/libs/examplemod-1.0.0.jar "out/$1"; }

rm -f "$SRC/SwordBot.java" "$SRC/BotBrain.java"
cp src/Recorder.java "$SRC/"
build recorder-only.jar
cp src/*.java "$SRC/"
build bot-and-recorder.jar

echo
echo "Done. Your jars:"
ls "$PWD"/out/*.jar
```

## File: server.sh

```bash
#!/bin/bash
# Sets up (first run) and starts a local 1.8.9 flat-world server.
set -e
cd "$(dirname "$0")"
mkdir -p server && cd server
if [ ! -f server.jar ]; then
  curl -L -o server.jar https://launcher.mojang.com/v1/objects/b58b2ceb36e01bcd8dbf49c8fb66c55a9f0676cd/server.jar
  echo "b58b2ceb36e01bcd8dbf49c8fb66c55a9f0676cd  server.jar" | shasum -c -
fi
if [ ! -f eula.txt ]; then
  read -p "Read https://aka.ms/MinecraftEULA . Type yes if you accept it: " answer
  [ "$answer" = "yes" ] || exit 1
  echo "eula=true" > eula.txt
fi
if [ ! -f server.properties ]; then
cat > server.properties <<PROPS
server-ip=127.0.0.1
server-port=25565
online-mode=true
level-type=FLAT
generate-structures=false
difficulty=1
gamemode=0
pvp=true
spawn-protection=0
spawn-monsters=false
spawn-animals=false
spawn-npcs=false
PROPS
fi
"$(/usr/libexec/java_home -v 1.8)/bin/java" -Xmx2G -jar server.jar nogui
```

## File: test.sh

```bash
#!/bin/bash
# Tests that run without Minecraft: bot decision logic and the knockback script.
set -e
cd "$(dirname "$0")"
out="$(mktemp -d)"
javac -d "$out" src/BotBrain.java tests/BrainTest.java
java -cp "$out" com.example.BrainTest
python3 -B tests/kbtest.py
```

## File: tests/BrainTest.java

```java
package com.example;

public class BrainTest {
    static void check(boolean ok, String what) {
        if (!ok) throw new AssertionError(what);
        System.out.println("ok  " + what);
    }
    public static void main(String[] args) {
        // Aim converges from any starting direction, on every level
        for (int l = 0; l < 4; l++) {
            int worst = 0;
            for (int ang = 0; ang < 360; ang += 15) {
                BotBrain b = new BotBrain(ang); b.setLevel(l);
                BotBrain.View v = new BotBrain.View();
                v.tx = 2.5 * Math.cos(Math.toRadians(ang)); v.tz = 2.5 * Math.sin(Math.toRadians(ang));
                int t = 0;
                for (; t < 100; t++) {
                    v.lookYaw = v.yaw;
                    BotBrain.Action a = b.tick(v);
                    v.yaw += a.yawDelta; v.pitch += a.pitchDelta;
                    if (a.attack) break;
                }
                worst = Math.max(worst, t);
            }
            check(worst < 100, BotBrain.LEVELS[l].name + " lands a click from any angle, worst tick " + worst);
        }
        BotBrain b = new BotBrain(1); b.setLevel(3);
        BotBrain.View v = new BotBrain.View(); v.tz = 3.6;
        check(!b.tick(v).attack, "no click out of reach");
        v.tz = 2.5; v.targetHurtTime = 8;
        check(!b.tick(v).attack, "no click while target is immune");
        v.targetHurtTime = 0;
        BotBrain.Action a = b.tick(v);
        check(a.attack && !a.forward && a.sprint, "hit releases W for that tick");
        a = b.tick(v);
        check(!a.attack && a.forward, "W pressed again and no click on the next tick");
        v.hurtTime = 10; v.onGround = true;
        check(b.tick(v).jump, "jump reset on the hit tick");
        v.hurtTime = 9;
        check(!b.tick(v).jump, "no jump afterwards");
        check(Math.abs(BotBrain.wrap(350) + 10) < 1e-4, "angle wrapping");
    }
}
```

## File: tests/kbtest.py

```python
import sys, json
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import knockback as k
me = {"pos":[0,4,0],"ground":True}
rows = [{"type":"start","me":1,"server":"x"},
        {"type":"tick","me":me,"others":[{"pos":[2,4,0],"sprinting":True}]},
        {"type":"velocity","id":2,"v":[9,9,9]},
        {"type":"velocity","id":1,"v":[0.3,0.36,0.4]},
        {"type":"explosion","v":[1.0,0.5,0.0]}]
got = list(k.samples(rows))
assert got == [("hit: me on ground, attacker sprinting", 0.5, 0.36), ("explosion", 1.0, 0.5)], got
print("knockback.py ok")
```
