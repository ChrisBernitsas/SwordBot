package com.example;

import io.netty.channel.Channel;
import io.netty.channel.ChannelDuplexHandler;
import io.netty.channel.ChannelHandlerContext;
import io.netty.channel.ChannelPromise;
import net.minecraft.client.Minecraft;
import net.minecraft.client.entity.EntityPlayerSP;
import net.minecraft.client.settings.GameSettings;
import net.minecraft.network.play.client.C02PacketUseEntity;
import net.minecraft.network.play.client.C08PacketPlayerBlockPlacement;
import net.minecraft.network.play.client.C0APacketAnimation;

/** Local read-only comparison of policy intent, movement input and emitted packets. */
final class CombatHud {
    boolean enabled;
    private final Minecraft mc;
    private Channel channel;
    private Traffic traffic;
    private String request, requestedRow, appliedRow, stateRow, wireRow;

    CombatHud(Minecraft mc) {
        this.mc = mc;
    }

    void request(int[] action) {
        if (!enabled) return;
        request = keys(action[2] == 1, action[3] == 2, action[2] == 2, action[3] == 1,
                       action[4] == 1, action[7] == 1, action[5] == 1)
                + "  LMB " + action[6] + "  RMB " + right(action[8]);
    }

    void sample(Channel scoped) {
        EntityPlayerSP me = mc.thePlayer;
        if (!enabled || me == null || me.movementInput == null || mc.currentScreen != null || scoped == null || !scoped.isActive()) {
            detach();
            return;
        }
        if (channel != scoped) {
            String pending = request;
            detach();
            request = pending;
            traffic = new Traffic();
            channel = scoped;
            // Observe outbound traffic on the verified loopback play connection only.
            channel.pipeline().addBefore("packet_handler", "swordbot_input_hud", traffic);
        }
        GameSettings k = mc.gameSettings;
        requestedRow = "Policy: " + (request != null ? request : "—");
        request = null;
        appliedRow = "Keys:   " + keys(k.keyBindForward.isKeyDown(), k.keyBindLeft.isKeyDown(),
                k.keyBindBack.isKeyDown(), k.keyBindRight.isKeyDown(), k.keyBindJump.isKeyDown(),
                k.keyBindSneak.isKeyDown(), k.keyBindSprint.isKeyDown())
                + "  LMB " + bit(k.keyBindAttack.isKeyDown(), "held") + "  RMB " + bit(k.keyBindUseItem.isKeyDown(), "held");
        long now = System.nanoTime();
        stateRow = String.format(java.util.Locale.ROOT,
                "Applied F/strafe %.2f/%.2f  block %s  sprint %s",
                me.movementInput.moveForward, me.movementInput.moveStrafe,
                me.isBlocking() ? "yes" : "no", me.isSprinting() ? "yes" : "no");
        wireRow = "Swing CPS " + traffic.swing.count(now) + "  Attack/s " + traffic.attack.count(now)
                + "  Use/s " + traffic.use.count(now);
    }

    void draw() {
        if (!enabled || stateRow == null || mc.currentScreen != null || mc.gameSettings.hideGUI) return;
        int y = mc.fontRendererObj.FONT_HEIGHT + 2;
        mc.fontRendererObj.drawStringWithShadow(requestedRow, 5, 5, 0xFFFFFF);
        mc.fontRendererObj.drawStringWithShadow(appliedRow, 5, 5 + y, 0xD3E7FF);
        mc.fontRendererObj.drawStringWithShadow(stateRow, 5, 5 + 2 * y, 0xB8F5D1);
        mc.fontRendererObj.drawStringWithShadow(wireRow, 5, 5 + 3 * y, 0xB8F5D1);
    }

    void detach() {
        if (channel != null && channel.pipeline().context(traffic) != null) channel.pipeline().remove(traffic);
        channel = null;
        traffic = null;
        requestedRow = appliedRow = stateRow = wireRow = null;
        request = null;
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
