package com.example;

import com.google.gson.JsonObject;
import io.netty.channel.Channel;
import io.netty.channel.ChannelDuplexHandler;
import io.netty.channel.ChannelHandlerContext;
import io.netty.channel.ChannelPromise;
import net.minecraft.client.Minecraft;
import net.minecraft.client.entity.EntityPlayerSP;
import net.minecraft.client.gui.Gui;
import net.minecraft.client.settings.GameSettings;
import net.minecraft.network.play.client.C02PacketUseEntity;
import net.minecraft.network.play.client.C08PacketPlayerBlockPlacement;
import net.minecraft.network.play.client.C0APacketAnimation;

/** Local read-only comparison of policy intent, movement input and emitted packets. */
final class CombatHud {
    private static final long PRESS_FLASH_NS = 100_000_000L;
    private final LocalHudLayout layout;
    private final Minecraft mc;
    private Channel channel;
    private Traffic traffic;
    private final boolean[] held = new boolean[9];
    private String request, requestedRow, stateRow, wireRow;
    private final WireRate leftPress = new WireRate(), rightPress = new WireRate();
    private boolean sprinting, blocking, sampled;

    boolean enabled() { return layout.keys.mode != 0 || layout.detail.mode != 0; }

    boolean toggleStats() {
        layout.stats.mode = layout.stats.mode == 0 ? 1 : 0;
        layout.save();
        return layout.stats.mode != 0;
    }

    void edit(net.minecraft.client.gui.GuiScreen parent) {
        dimensions();
        mc.displayGuiScreen(layout.editor(this::drawKeys, () -> drawStats(null), this::drawDetail, parent));
    }

    String toggle(boolean diagnostics) {
        LocalHudLayout.Panel panel = diagnostics ? layout.detail : layout.keys;
        panel.mode ^= 1;
        if (!enabled()) detach();
        layout.save();
        return (diagnostics ? "diagnostics " : "keystrokes ") + (panel.mode == 0 ? "off" : "on");
    }

    void press(int bindingCode) {
        if (!enabled() || mc.currentScreen != null) return;
        long now = System.nanoTime();
        GameSettings keys = mc.gameSettings;
        if (bindingCode == keys.keyBindAttack.getKeyCode()) leftPress.mark(now);
        if (bindingCode == keys.keyBindUseItem.getKeyCode()) rightPress.mark(now);
    }

    CombatHud(Minecraft mc) {
        this.mc = mc;
        layout = new LocalHudLayout(mc);
    }

    void request(int[] action) {
        if (!enabled()) return;
        request = keys(action[2] == 1, action[3] == 2, action[2] == 2, action[3] == 1,
                       action[4] == 1, action[7] == 1, action[5] == 1)
                + "  LMB " + action[6] + "  RMB " + right(action[8]);
    }

    void sample(boolean allowed, Channel scoped) {
        EntityPlayerSP me = mc.thePlayer;
        if (!enabled() || me == null || me.movementInput == null || mc.currentScreen != null || !allowed) {
            detach();
            return;
        }
        if (scoped != null && !scoped.isActive()) scoped = null;
        if (channel != scoped) {
            String pending = request;
            detach();
            request = pending;
            channel = scoped;
            // Observe outbound traffic on the verified loopback play connection only.
            if (channel != null) {
                traffic = new Traffic();
                channel.pipeline().addBefore("packet_handler", "swordbot_input_hud", traffic);
            }
        }
        GameSettings k = mc.gameSettings;
        requestedRow = "Policy: " + (request != null ? request : "—");
        request = null;
        held[0] = k.keyBindForward.isKeyDown();
        held[1] = k.keyBindLeft.isKeyDown();
        held[2] = k.keyBindBack.isKeyDown();
        held[3] = k.keyBindRight.isKeyDown();
        held[4] = k.keyBindJump.isKeyDown();
        held[5] = k.keyBindSneak.isKeyDown();
        held[6] = k.keyBindSprint.isKeyDown();
        held[7] = k.keyBindAttack.isKeyDown();
        held[8] = k.keyBindUseItem.isKeyDown();
        sprinting = me.isSprinting();
        blocking = me.isBlocking();
        long now = System.nanoTime();
        if (layout.detail.mode != 0) {
            stateRow = String.format(java.util.Locale.ROOT, "Axes %.2f/%.2f  Velocity %.3f %.3f %.3f",
                    me.movementInput.moveForward, me.movementInput.moveStrafe,
                    me.motionX, me.motionY, me.motionZ);
            wireRow = traffic == null ? "Wire rates unavailable" : "Wire/s  swings " + traffic.swing.count(now) + "   attacks " + traffic.attack.count(now)
                    + "   use " + traffic.use.count(now);
        }
        sampled = true;
    }

    void draw(RoundClient rounds) {
        if (mc.currentScreen != null || mc.gameSettings.hideGUI) return;
        dimensions();
        if (layout.keys.mode != 0 && sampled) layout.draw(layout.keys, this::drawKeys);
        if (layout.detail.mode != 0 && sampled) layout.draw(layout.detail, this::drawDetail);
        if (layout.stats.mode != 0) layout.draw(layout.stats, () -> drawStats(rounds == null || !rounds.onLoopback() ? null : rounds.combatStats()));
    }

    private void dimensions() {
        layout.keys.logicalWidth = 131;
        layout.keys.logicalHeight = 88;
    }

    private void drawKeys() {
        tile(0, 44, 0, 43, "W", false);
        tile(1, 0, 18, 43, "A", false);
        tile(2, 44, 18, 43, "S", false);
        tile(3, 88, 18, 43, "D", false);
        tile(4, 0, 36, 131, "Space", false);
        tile(5, 0, 54, 65, "Shift", false);
        tile(6, 66, 54, 65, "Sprint", false);
        long now = System.nanoTime();
        tile(7, 0, 72, 65, "LMB " + leftPress.count(now) + " CPS", leftPress.recent(now, PRESS_FLASH_NS));
        tile(8, 66, 72, 65, "RMB " + rightPress.count(now) + " CPS", rightPress.recent(now, PRESS_FLASH_NS));
    }

    private void drawDetail() {
        Gui.drawRect(0, 0, layout.detail.logicalWidth, layout.detail.logicalHeight, 0xCC15191D);
        if (!sampled || stateRow == null) {
            mc.fontRendererObj.drawStringWithShadow("Combat input diagnostics", 5, 5, 0xFFFFFF);
            return;
        }
        String applied = "Bindings: " + keys(held[0], held[1], held[2], held[3], held[4], held[5], held[6])
                + "   LMB " + bit(held[7], "held") + "  RMB " + bit(held[8], "held");
        mc.fontRendererObj.drawStringWithShadow(requestedRow, 5, 5, 0xFFFFFF);
        mc.fontRendererObj.drawStringWithShadow(applied, 5, 17, 0xD3E7FF);
        mc.fontRendererObj.drawStringWithShadow("Sprinting " + sprinting + "   Blocking " + blocking, 5, 29, 0xFFFFFF);
        mc.fontRendererObj.drawStringWithShadow(stateRow, 5, 41, 0xB8F5D1);
        mc.fontRendererObj.drawStringWithShadow(wireRow, 5, 53, 0xD3E7FF);
    }

    private void drawStats(JsonObject data) {
        Gui.drawRect(0, 0, layout.stats.logicalWidth, layout.stats.logicalHeight, 0xCC15191D);
        stat(0, "Combat statistics (server)", 0xFFFFFF);
        if (data == null) {
            stat(1, "Waiting for a managed round", 0xC6CDD5);
            return;
        }
        int incoming = number(data, "incoming_hits"), blocked = number(data, "blocked_hits");
        int overrides = number(data, "incoming_overrides"), blockedOverrides = number(data, "blocked_overrides");
        int resets = number(data, "sprint_resets_into_accepted_hits"), eligible = number(data, "eligible_sprint_followups");
        stat(1, "Incoming " + incoming + "  Blocked " + blocked + " (" + percent(blocked, incoming) + ")", 0xFFFFFF);
        String saved = String.format(java.util.Locale.ROOT, "Block saved %.2f HP", data.get("effective_hp_prevented").getAsDouble());
        int unscored = number(data, "unscored_blocks");
        stat(2, saved + (unscored == 0 ? "" : "  (" + unscored + " unknown)"), 0xB8F5D1);
        stat(3, "Normal " + (incoming - overrides) + "  Overrides " + overrides, 0xFFFFFF);
        stat(4, "Overrides blocked " + blockedOverrides + "  Open " + (overrides - blockedOverrides), 0xFFFFFF);
        stat(5, "Outgoing " + number(data, "damage_accepted") + "  Crit " + number(data, "critical_signatures")
                + "  Sprint " + number(data, "sprint_hits"), 0xFFFFFF);
        stat(6, "Resets " + resets + "/" + eligible + " (" + percent(resets, eligible) + ")  Starts "
                + number(data, "reported_sprint_restarts_after_clear"), 0xFFFFFF);
        stat(7, "W-tap / S-tap / sneak unconfirmed", 0xC6CDD5);
        stat(8, "Block / sprint key unconfirmed", 0xC6CDD5);
        stat(9, "Other / ambiguous " + number(data, "reset_cause_ambiguous"), 0xC6CDD5);
    }

    private void stat(int row, String text, int color) {
        if (layout.stats.visible(row)) mc.fontRendererObj.drawStringWithShadow(text, 5, 5 + 12 * row, color);
    }

    private static int number(JsonObject data, String key) {
        return data.has(key) ? data.get(key).getAsInt() : 0;
    }

    private static String percent(int count, int total) {
        return total == 0 ? "-" : Math.round(100.0 * count / total) + "%";
    }

    private void tile(int index, int x, int y, int width, String label, boolean flash) {
        if (!layout.keys.visible(index)) return;
        boolean on = held[index];
        Gui.drawRect(x, y, x + width, y + 16, on ? 0xCC375872 : flash ? 0xCC344453 : 0xAA15191D);
        mc.fontRendererObj.drawStringWithShadow(label, x + (width - mc.fontRendererObj.getStringWidth(label)) / 2,
                y + 4, on ? 0xFFFFFF : 0xC6CDD5);
    }

    void detach() {
        if (channel != null && channel.pipeline().context(traffic) != null) channel.pipeline().remove(traffic);
        channel = null;
        traffic = null;
        sampled = false;
        requestedRow = stateRow = wireRow = request = null;
    }

    private static String right(int value) {
        return value == 0 ? "up" : value == 1 ? "hold" : value == 2 ? "press+hold" : "tap";
    }

    private static String bit(boolean on, String label) { return on ? label : "·"; }

    private static String keys(boolean w, boolean a, boolean s, boolean d, boolean j, boolean sneak, boolean sprint) {
        return bit(w,"W") + " " + bit(a,"A") + " " + bit(s,"S") + " " + bit(d,"D") + " "
                + bit(j,"JUMP") + " " + bit(sneak,"SNEAK") + " " + bit(sprint,"SPRINT");
    }

    private static final class Traffic extends ChannelDuplexHandler {
        final WireRate swing = new WireRate(), attack = new WireRate(), use = new WireRate();

        @Override public void write(ChannelHandlerContext ctx, Object msg, ChannelPromise promise) throws Exception {
            if (msg instanceof C0APacketAnimation) swing.mark(System.nanoTime());
            else if (msg instanceof C08PacketPlayerBlockPlacement) use.mark(System.nanoTime());
            else if (msg instanceof C02PacketUseEntity
                    && ((C02PacketUseEntity) msg).getAction() == C02PacketUseEntity.Action.ATTACK) attack.mark(System.nanoTime());
            super.write(ctx, msg, promise);
        }
    }
}
