package com.example;

import java.io.IOException;
import java.util.Random;

import net.minecraft.client.Minecraft;
import net.minecraft.client.network.NetworkPlayerInfo;
import net.minecraft.client.entity.EntityPlayerSP;
import net.minecraft.client.gui.GuiGameOver;
import net.minecraft.client.gui.GuiButton;
import net.minecraft.client.gui.GuiScreen;
import net.minecraft.client.gui.GuiTextField;
import net.minecraft.client.gui.GuiIngameMenu;
import net.minecraft.client.settings.GameSettings;
import net.minecraft.client.settings.KeyBinding;
import net.minecraft.entity.player.EntityPlayer;
import net.minecraft.util.ChatComponentText;
import net.minecraftforge.client.event.RenderGameOverlayEvent;
import net.minecraftforge.common.MinecraftForge;
import net.minecraftforge.fml.client.registry.ClientRegistry;
import net.minecraftforge.fml.common.Mod;
import net.minecraftforge.fml.common.event.FMLInitializationEvent;
import net.minecraftforge.fml.common.eventhandler.SubscribeEvent;
import net.minecraftforge.fml.common.gameevent.InputEvent;
import net.minecraftforge.fml.common.gameevent.TickEvent;
import org.lwjgl.input.Keyboard;
import org.lwjgl.input.Mouse;

@Mod(modid = "swordbot", version = "0.1", clientSideOnly = true)
public class SwordBot {

    private final Minecraft mc = Minecraft.getMinecraft();
    private final BotBrain brain = new BotBrain(System.nanoTime());
    private final BotBrain fixedBrain = new BotBrain(System.nanoTime());
    private boolean fixedRule, practiceRound;
    private final PracticeHacker practice = new PracticeHacker(System.nanoTime());
    private final KeyBinding toggleKey = new KeyBinding("Enable or disable SwordBot", Keyboard.KEY_F8, "SwordBot");
    private final CombatHud hud = new CombatHud(mc);
    private final KeyBinding hudEditor = new KeyBinding("Open SwordBot settings", Keyboard.KEY_F12, "SwordBot");
    private final SwordBotSettings settings = new SwordBotSettings(
            mc.mcDataDir.toPath().resolve("config/swordbot.properties"));
    private final CompMcDuel privateDuel = SwordBot.class.getResource(CompMcDuel.RESOURCE) == null
            ? null : new CompMcDuel(mc, this::say, settings);
    private boolean enabled = false;
    private boolean oldPause = true;
    private boolean roundManaged;
    private boolean roundPause;
    private int activeRound = -1;
    private RollingClicks roundClicks;
    private final Random policyRandom = new Random();
    private TrainedPolicy policy;
    private V2Policy v2;
    private V2LiveInput v2Input;
    private boolean v2Reset;
    private String policyName;
    private boolean sampled, policyReset;

    @Mod.EventHandler
    public void init(FMLInitializationEvent event) {
        ClientRegistry.registerKeyBinding(toggleKey);
        ClientRegistry.registerKeyBinding(hudEditor);
        applyLocalDifficulty();
        MinecraftForge.EVENT_BUS.register(this);
    }

    @SubscribeEvent
    public void onKey(InputEvent.KeyInputEvent event) {
        if (hudEditor.isPressed()) openSettings();
        if (hasHudScope() && Keyboard.getEventKeyState() && !Keyboard.isRepeatEvent()) {
            hud.press(Keyboard.getEventKey());
        }
        if (toggleKey.isPressed()) toggleController();
    }

    private boolean managedLocally() {
        Recorder recorder = Recorder.instance();
        return roundManaged || recorder != null && recorder.rounds.managesBot();
    }

    private void toggleController() {
        if (privateDuel != null && privateDuel.active()) {
            disarmPrivate("manual");
        } else if (privateDuel != null && privateDuel.onServer()) {
            privateDuel.arm();
        } else if (managedLocally()) {
            say("Bot is managed by /round.");
        } else {
            toggleLocal();
        }
    }

    private void applyLocalDifficulty() {
        fixedRule = settings.localDifficulty == BotBrain.LEVELS.length;
        if (!fixedRule) brain.setLevel(settings.localDifficulty);
        activeBrain().reset();
    }

    private String localDifficultyName() {
        return settings.localDifficulty == BotBrain.LEVELS.length
                ? "Fixed rule" : BotBrain.LEVELS[settings.localDifficulty].name;
    }

    private boolean hasHudScope() {
        return isLocal() || privateDuel != null && privateDuel.onServer();
    }

    private void toggleLocal() {
        if (enabled) {
            disable("Bot off");
        } else if (!isLocal()) {
            say("Bot only runs on a local server (localhost)");
        } else {
            enabled = true;
            activeBrain().reset();
            oldPause = mc.gameSettings.pauseOnLostFocus;
            mc.gameSettings.pauseOnLostFocus = false;
            say("Bot on: " + opponentName());
        }
    }

    private void openSettings() {
        mc.displayGuiScreen(new GuiScreen() {
            private GuiTextField target;
            private String notice;
            private boolean modelsOpen;
            private int firstModelRow;
            private int visibleModelRows;
            private String targetText = settings.target;

            @Override public void initGui() {
                buttonList.clear();
                int x = width / 2 - 105;
                if (modelsOpen) {
                    int panelWidth = Math.min(width - 12, 320);
                    int left = (width - panelWidth) / 2;
                    visibleModelRows = Math.max(1, (height - 98) / 20);
                    firstModelRow = Math.max(0, Math.min(firstModelRow, CompMcModels.ROWS.size() - visibleModelRows));
                    add(1, left, 50, panelWidth, "Choose model  ^", true);
                    for (int i = firstModelRow; i < CompMcModels.ROWS.size()
                            && i < firstModelRow + visibleModelRows; i++) {
                        CompMcModels.Row row = CompMcModels.ROWS.get(i);
                        String title = row.id == null ? row.title
                                : (row.id.equals(settings.model) ? "* " : "  ") + row.title;
                        add(100 + i, left, 70 + (i - firstModelRow) * 20, panelWidth,
                                fontRendererObj.trimStringToWidth(title, panelWidth - 10), row.id != null);
                    }
                    int footer = height - 26;
                    add(10, left, footer, 62, "Up", firstModelRow > 0);
                    add(11, left + panelWidth - 62, footer, 62, "Down",
                            firstModelRow + visibleModelRows < CompMcModels.ROWS.size());
                    return;
                }
                boolean privateServer = privateDuel != null && privateDuel.onServer();
                boolean armed = privateDuel != null && privateDuel.active();
                boolean managed = managedLocally();
                add(0, x, 25, 210, managed ? "Managed by /round" : (armed || enabled ? "Disable" : "Enable"),
                        privateServer || isLocal() && !managed);
                add(1, x, 50, 138, CompMcModels.ROWS.isEmpty() ? "No private models"
                        : settings.model + "  v", !armed && !CompMcModels.ROWS.isEmpty());
                add(2, x + 143, 50, 67, settings.sampled ? "Sampled" : "Greedy", !armed);
                add(3, x, 75, 52, "- CPS", !armed && settings.cps > 1);
                add(4, x + 158, 75, 52, "+ CPS", !armed && settings.cps < 30);
                add(5, x + 143, 100, 67, "Set target", !armed);
                add(6, x, 130, 210, "HUD layout and visibility", true);
                add(7, x, 180, 210, "Done", true);
                add(9, x, 155, 210, "Local difficulty: " + localDifficultyName(), isLocal() && !managed);
                target = new GuiTextField(8, fontRendererObj, x, 101, 138, 18);
                target.setMaxStringLength(16);
                target.setText(targetText);
                target.setEnabled(!armed);
            }

            private void add(int id, int x, int y, int w, String label, boolean enabled) {
                GuiButton button = new GuiButton(id, x, y, w, 20, label);
                button.enabled = enabled;
                buttonList.add(button);
            }

            @Override protected void actionPerformed(GuiButton button) {
                if (button.id >= 100 && modelsOpen) {
                    settings.model = CompMcModels.ROWS.get(button.id - 100).id;
                    settings.save();
                    notice = settings.description();
                    modelsOpen = false;
                    initGui();
                    return;
                }
                if (!modelsOpen) targetText = target.getText();
                switch (button.id) {
                    case 0: toggleController(); break;
                    case 1: modelsOpen = !modelsOpen; break;
                    case 2: settings.sampled = !settings.sampled; settings.save(); break;
                    case 3: settings.cps--; settings.save(); break;
                    case 4: settings.cps++; settings.save(); break;
                    case 5:
                        try {
                            settings.target = CompMcScope.targetName(target.getText());
                            targetText = settings.target;
                            settings.save();
                            notice = "Target: " + settings.selectedTarget();
                        } catch (IllegalArgumentException e) {
                            notice = e.getMessage();
                        }
                        break;
                    case 6: hud.edit(this); return;
                    case 7: mc.displayGuiScreen(null); return;
                    case 10: firstModelRow -= visibleModelRows; break;
                    case 11: firstModelRow += visibleModelRows; break;
                    case 9:
                        settings.localDifficulty = (settings.localDifficulty + 1) % (BotBrain.LEVELS.length + 1);
                        settings.save();
                        applyLocalDifficulty();
                        break;
                    default: return;
                }
                initGui();
            }

            @Override public void handleMouseInput() throws IOException {
                int wheel = Mouse.getEventDWheel();
                if (modelsOpen && wheel != 0) {
                    firstModelRow -= Integer.signum(wheel) * 3;
                    initGui();
                }
                super.handleMouseInput();
            }

            @Override protected void mouseClicked(int x, int y, int button) throws IOException {
                if (!modelsOpen) target.mouseClicked(x, y, button);
                super.mouseClicked(x, y, button);
            }

            @Override protected void keyTyped(char c, int key) throws IOException {
                if (modelsOpen && key == Keyboard.KEY_ESCAPE) {
                    modelsOpen = false;
                    initGui();
                } else if (!modelsOpen && !target.textboxKeyTyped(c, key)) super.keyTyped(c, key);
            }

            @Override public void updateScreen() { if (!modelsOpen) target.updateCursorCounter(); }

            @Override public void drawScreen(int x, int y, float tick) {
                drawDefaultBackground();
                drawCenteredString(fontRendererObj, "SwordBot", width / 2, 8, 0xffffff);
                if (!modelsOpen) {
                    drawCenteredString(fontRendererObj, settings.cps + " CPS", width / 2, 81, 0xffffff);
                    target.drawTextBox();
                    if (notice != null) drawCenteredString(fontRendererObj, notice, width / 2, 205, 0xffffff);
                }
                super.drawScreen(x, y, tick);
            }

            @Override public boolean doesGuiPauseGame() { return false; }
        });
    }

    @SubscribeEvent
    public void onMouse(InputEvent.MouseInputEvent event) {
        if (hasHudScope() && Mouse.getEventButton() >= 0 && Mouse.getEventButtonState()) {
            hud.press(Mouse.getEventButton() - 100);
        }
    }

    @SubscribeEvent
    public void onTick(TickEvent.ClientTickEvent event) {
        if (event.phase == TickEvent.Phase.END) {
            if (hud.enabled()) {
                Recorder recorder = Recorder.instance();
                hud.sample(hasHudScope(), recorder != null && isLocal() ? recorder.rounds.verifiedSocket() : null);
            }
            return;
        }
        if (privateDuel != null) {
            privateDuel.observeConnection();
            privateDuel.recordMatch(Recorder.instance());
        }
        if (privateDuel != null && privateDuel.active()) {
            try {
                String reason = privateDuel.endReason();
                if (reason != null) disarmPrivate(reason);
                else privateDuel.tick(this);
            } catch (RuntimeException error) {
                disarmPrivate("client error");
                error.printStackTrace();
            }
            return;
        }
        Recorder recorder = Recorder.instance();
        RoundClient rounds = recorder == null ? null : recorder.rounds;
        boolean managed = rounds != null && rounds.managesBot();
        if (managed != roundManaged) {
            roundManaged = managed;
            activeRound = -1;
            policyName = null;
            policy = null;
            clearV2Input();
            v2 = null;
            practiceRound = false;
            if (managed) {
                if (enabled) disable(null);
                roundPause = mc.gameSettings.pauseOnLostFocus;
                mc.gameSettings.pauseOnLostFocus = false;
                if (mc.currentScreen instanceof GuiIngameMenu) mc.displayGuiScreen(null);
            } else {
                releaseAll();
                mc.gameSettings.pauseOnLostFocus = roundPause;
                applyLocalDifficulty();
            }
        }
        if (managed) {
            if (!rounds.fighting()) {
                if (activeRound >= 0) releaseAll();
                activeRound = -1;
                clearV2Input();
                return;
            }
            if (activeRound != rounds.roundId()) {
                selectRoundOpponent(rounds.opponent(), rounds.botCps());
                if (!practiceRound) activeBrain().reset();
                activeRound = rounds.roundId();
            }
        } else if (!enabled) return;
        EntityPlayerSP me = mc.thePlayer;
        if (me == null || mc.theWorld == null || !isLocal()) {
            if (managed) releaseAll(); else disable(null);
            return;
        }
        if (mc.currentScreen instanceof GuiGameOver) {
            releaseAll();
            if (!managed) {
                me.respawnPlayer();
                mc.displayGuiScreen(null);
                activeBrain().reset();
            }
            return;
        }
        // Only the pause menu is dismissed, and only while the verified local round is active.
        // Other screens keep the ordinary input-release behavior.
        if (managed && rounds.onLoopback() && mc.currentScreen instanceof GuiIngameMenu) {
            mc.displayGuiScreen(null);
        }
        EntityPlayer target = nearest(me, managed ? rounds.targetId() : null);
        if (mc.currentScreen != null || target == null) {
            releaseAll();
            if (!practiceRound) activeBrain().reset();
            if (policy != null) resetPolicy();
            return;
        }
        if (policyName != null) {
            if (v2 != null && managed && rounds.onLoopback()) playV2(me, target, recorder, rounds);
            else if (policy != null && managed && rounds.onLoopback()) playPolicy(me, target, recorder);
            else releaseAll();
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

        BotBrain.Action a = practiceRound ? practice.tick(v) : activeBrain().tick(v);
        turn(me, a.yawDelta, a.pitchDelta);
        if (fixedRule && !practiceRound) BotBrain.applyFixedRule(v, a, me.rotationYaw, me.rotationPitch);

        GameSettings keys = mc.gameSettings;
        hold(keys.keyBindForward, a.forward);
        hold(keys.keyBindBack, a.back);
        hold(keys.keyBindLeft, a.left);
        hold(keys.keyBindRight, a.right);
        hold(keys.keyBindJump, a.jump);
        hold(keys.keyBindSprint, a.sprint);
        // One normal click, released straight away. The game does the hit detection.
        if (a.attack) tapAttack(managed);
    }

    private void tapAttack(boolean managed) {
        if (managed) {
            long now = System.nanoTime();
            if (roundClicks.remaining(now) == 0) return;
            roundClicks.spend(now, 1);
        }
        queuePress(mc.gameSettings.keyBindAttack, true);
    }

    private void selectRoundOpponent(String name, int cps) {
        roundClicks = new RollingClicks(cps);
        policyName = null;
        policy = null;
        clearV2Input();
        v2 = null;
        practiceRound = "p4".equals(name);
        if (practiceRound) {
            practice.reset();
            return;
        }
        int modeAt = name.lastIndexOf('-');
        if (modeAt > 0 && RoundClient.isV2(name.substring(0, modeAt))) {
            policyName = name.substring(0, modeAt);
            sampled = name.endsWith("-sampled");
            try {
                v2 = V2Policy.load(SwordBot.class.getResourceAsStream(
                        "/assets/swordbot/policies/" + policyName + ".bin"), cps);
            } catch (IOException error) {
                say(error.getMessage());
            }
            return;
        }
        if (name.matches("v[34]-(greedy|sampled)")) {
            policyName = name.substring(0, 2);
            sampled = name.endsWith("-sampled");
            try {
                policy = TrainedPolicy.load(SwordBot.class.getResourceAsStream(
                        "/assets/swordbot/policies/" + policyName + ".bin"));
                resetPolicy();
            } catch (IOException error) {
                say(error.getMessage());
                System.err.println("[SwordBot] " + error.getMessage());
            }
            return;
        }
        fixedRule = "fixed".equals(name);
        if (fixedRule) return;
        for (int i = 0; i < BotBrain.LEVELS.length; i++) {
            if (BotBrain.LEVELS[i].name.equalsIgnoreCase(name)) {
                brain.setLevel(i);
                return;
            }
        }
    }

    private void clearV2Input() {
        if (v2Input != null) v2Input.close();
        v2Input = null;
        if (v2 != null) v2.reset();
        v2Reset = true;
    }

    private void playV2(EntityPlayerSP own, EntityPlayer target, Recorder recorder, RoundClient rounds) {
        if (v2Input == null) {
            v2Input = new V2LiveInput(mc, rounds.verifiedSocket(), target);
            if (!v2Input.hasCounters()) say("Some V2 cooldown counters are unavailable in this client mapping.");
        }
        playV2(own, target, recorder, v2, v2Input, sampled, null);
    }

    void playV2(EntityPlayerSP own, EntityPlayer target, Recorder recorder, V2Policy model,
                V2LiveInput input, boolean sampling, CompMcDuel duel) {
        long now = System.nanoTime();
        float[] features = input.observe(model, now, own, target);
        double[] draws = null;
        if (sampling) {
            draws = new double[V2Policy.HEADS];
            for (int i = 0; i < draws.length; i++) draws[i] = policyRandom.nextDouble();
        }
        int[] a = model.choose(model.logits(features), draws);
        hud.request(a);
        int[] requested = recorder != null && recorder.unifiedRecording() ? a.clone() : null;
        float pitch = own.rotationPitch;
        own.setAngles(model.yaw[a[0]], -model.pitch[a[1]]);
        if (duel != null && (a[6] > 0 || a[8] != 0)) {
            // Use the client's regular picker for this decision's camera and current world.
            mc.entityRenderer.getMouseOver(1.0F);
            if (!duel.canAttack()) a[6] = 0;
            if (!duel.canUse()) a[8] = 0;
        }
        model.remember(a, pitch, own.rotationPitch);
        if (recorder != null) {
            String name = duel == null ? policyName : duel.modelName();
            recorder.policyDecision(name, duel == null ? v2Reset : input.firstDecision(),
                    new double[0], features, draws, a, now);
            if (requested != null) recorder.modelInput(name, duel == null ? null : CompMcModels.checkpointHash(name),
                    sampling, now, model.terrainWidth, features, requested, a,
                    own.rotationYaw, own.rotationPitch, target.getEntityId());
            if (duel == null) v2Reset = false;
        }
        GameSettings keys = mc.gameSettings;
        hold(keys.keyBindForward, a[2] == 1);
        hold(keys.keyBindBack, a[2] == 2);
        hold(keys.keyBindRight, a[3] == 1);
        hold(keys.keyBindLeft, a[3] == 2);
        hold(keys.keyBindJump, a[4] == 1);
        hold(keys.keyBindSprint, a[5] == 1);
        hold(keys.keyBindSneak, a[7] == 1);
        hold(keys.keyBindUseItem, a[8] == 1 || a[8] == 2);
        for (int i = 0; i < a[6]; i++) queuePress(keys.keyBindAttack, true);
        if (a[8] >= 2) queuePress(keys.keyBindUseItem, true);
    }

    @SubscribeEvent
    public void onOverlay(RenderGameOverlayEvent.Post event) {
        Recorder recorder = Recorder.instance();
        if (event.type == RenderGameOverlayEvent.ElementType.ALL && hasHudScope())
            hud.draw(recorder == null ? null : recorder.rounds);
    }

    private void disarmPrivate(String reason) {
        releaseAll();
        privateDuel.close();
        say("Private duel disarmed: " + reason);
    }

    private void resetPolicy() {
        policy.reset();
        policyReset = true;
    }

    private void playPolicy(EntityPlayerSP own, EntityPlayer target, Recorder recorder) {
        double[] input = {own.posX, own.posY, own.posZ, own.motionX, own.motionY, own.motionZ,
                own.rotationYaw, own.rotationPitch, own.getHealth(), own.hurtTime,
                own.onGround ? 1 : 0, own.isSprinting() ? 1 : 0,
                target.posX, target.posY, target.posZ, target.rotationYaw, target.hurtTime,
                target.onGround ? 1 : 0, target.isSprinting() ? 1 : 0};
        if (policy.features == 40) {
            input = java.util.Arrays.copyOf(input, 21);
            input[19] = ping(own);
            input[20] = ping(target);
        }
        float[] features = policy.encode(input);
        double[] draws = null;
        if (sampled) {
            draws = new double[TrainedPolicy.HEADS];
            for (int i = 0; i < draws.length; i++) draws[i] = policyRandom.nextDouble();
        }
        int[] a = policy.choose(policy.logits(features), draws);
        policy.remember(a);
        recorder.policyDecision(policyName, policyReset, input, features, draws, a);
        policyReset = false;

        // The policy was trained at sensitivity .5 (one mouse count = .15 degrees).
        own.setAngles(policy.yaw[a[0]], -policy.pitch[a[1]]);
        GameSettings keys = mc.gameSettings;
        hold(keys.keyBindForward, a[2] == 1);
        hold(keys.keyBindBack, a[2] == 2);
        hold(keys.keyBindRight, a[3] == 1);
        hold(keys.keyBindLeft, a[3] == 2);
        hold(keys.keyBindJump, a[4] == 1);
        hold(keys.keyBindSprint, a[5] == 1);
        if (a[6] == 1) tapAttack(true);
    }

    private int ping(EntityPlayer player) {
        NetworkPlayerInfo info = mc.getNetHandler().getPlayerInfo(player.getUniqueID());
        return info == null ? 0 : Math.max(0, info.getResponseTime());
    }

    private BotBrain activeBrain() {
        return fixedRule ? fixedBrain : brain;
    }

    private String opponentName() {
        return fixedRule ? "Fixed rule (body-yaw clients)" : brain.level().name;
    }

    /** Turns in whole mouse steps at the current sensitivity, like a real mouse. */
    private void turn(EntityPlayerSP me, float yawDelta, float pitchDelta) {
        float f = mc.gameSettings.mouseSensitivity * 0.6f + 0.2f;
        float scale = f * f * f * 8.0f;
        int mouseX = Math.round(yawDelta / (scale * 0.15f));
        int mouseY = Math.round(-pitchDelta / (scale * 0.15f));
        me.setAngles(mouseX * scale, mouseY * scale);
    }

    private EntityPlayer nearest(EntityPlayerSP me, Integer roundTarget) {
        EntityPlayer best = null;
        double bestDistance = roundTarget == null ? 40.0 : Double.POSITIVE_INFINITY;
        for (EntityPlayer p : mc.theWorld.playerEntities) {
            if (roundTarget != null && p.getEntityId() != roundTarget) continue;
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

    private void queuePress(KeyBinding key, boolean localHud) {
        KeyBinding.onTick(key.getKeyCode());
        if (localHud) hud.press(key.getKeyCode());
    }

    private void hold(KeyBinding key, boolean down) {
        KeyBinding.setKeyBindState(key.getKeyCode(), down);
    }

    void releaseAll() {
        GameSettings k = mc.gameSettings;
        for (KeyBinding key : new KeyBinding[] {k.keyBindForward, k.keyBindBack, k.keyBindLeft,
                k.keyBindRight, k.keyBindJump, k.keyBindSprint, k.keyBindSneak, k.keyBindUseItem}) {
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
