package com.example;

import java.io.BufferedWriter;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.OutputStreamWriter;
import java.io.Writer;
import java.lang.reflect.Field;
import java.util.Locale;

import com.google.gson.JsonPrimitive;
import io.netty.buffer.Unpooled;
import io.netty.channel.Channel;
import io.netty.channel.ChannelDuplexHandler;
import io.netty.channel.ChannelHandlerContext;
import io.netty.channel.ChannelPromise;
import net.minecraft.client.Minecraft;
import net.minecraft.client.entity.EntityPlayerSP;
import net.minecraft.client.network.NetworkPlayerInfo;
import net.minecraft.client.multiplayer.WorldClient;
import net.minecraft.client.settings.GameSettings;
import net.minecraft.client.settings.KeyBinding;
import net.minecraft.entity.player.EntityPlayer;
import net.minecraft.item.Item;
import net.minecraft.item.ItemStack;
import net.minecraft.network.Packet;
import net.minecraft.network.PacketBuffer;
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
@Mod(modid = "combatrecorder", version = "0.2", clientSideOnly = true)
public class Recorder {

    private static final String HANDLER = "combatrecorder";
    private final Minecraft mc = Minecraft.getMinecraft();
    private final KeyBinding key = new KeyBinding("Start/stop recording", Keyboard.KEY_J, "CombatRecorder");
    private RecordingEvents events;
    private Writer out;
    private Channel channel;
    private WorldClient world;
    private int playerId;
    private int tick;

    @Mod.EventHandler
    public void init(FMLInitializationEvent event) {
        ClientRegistry.registerKeyBinding(key);
        MinecraftForge.EVENT_BUS.register(this);
    }

    @SubscribeEvent
    public void onKey(InputEvent.KeyInputEvent event) {
        if (!key.isPressed()) return;
        if (out == null) start(); else stop("manual", "Recording saved");
    }

    @SubscribeEvent
    public void onTick(TickEvent.ClientTickEvent event) {
        if (event.phase != TickEvent.Phase.END || out == null) return;
        if (mc.thePlayer == null || mc.thePlayer.getEntityId() != playerId
                || mc.theWorld != world || mc.getNetHandler() == null || !channel.isOpen()) {
            stop("player_or_connection_changed", null);
            return;
        }
        try {
            writeTick(mc.thePlayer);
            events.drainTo(out);
            tick++;
        } catch (IOException e) {
            stop("write_error", "Recording failed: " + e.getMessage());
        }
    }

    private void start() {
        if (mc.thePlayer == null || mc.theWorld == null || mc.getNetHandler() == null) return;
        try {
            channel = findChannel(mc.getNetHandler().getNetworkManager());
            File dir = new File(mc.mcDataDir, "combat-recordings");
            dir.mkdirs();
            File file = File.createTempFile(System.currentTimeMillis() + "-", ".jsonl", dir);
            out = new BufferedWriter(new OutputStreamWriter(new FileOutputStream(file), "UTF-8"));
            events = new RecordingEvents();
            world = mc.theWorld;
            playerId = mc.thePlayer.getEntityId();
            tick = 0;
            String server = mc.getCurrentServerData() == null ? "singleplayer" : mc.getCurrentServerData().serverIP;
            events.add("start", ",\"schema\":2,\"me\":" + playerId + ",\"server\":" + new JsonPrimitive(server));
            channel.pipeline().addBefore("packet_handler", HANDLER, new Tap(events));
            say("Recording to " + file.getName());
        } catch (Exception e) {
            stop("start_error", "Could not start: " + e);
        }
    }

    private void stop(String reason, String message) {
        if (events != null) events.finish(reason);
        try (Writer writer = out) {
            if (writer != null && events != null) events.drainTo(writer);
        } catch (IOException e) {
            message = "Problem closing recording: " + e.getMessage();
        }
        try {
            if (channel != null && channel.pipeline().get(HANDLER) != null) channel.pipeline().remove(HANDLER);
        } catch (Exception e) {
            message = "Problem detaching recorder: " + e.getMessage();
        }
        out = null;
        events = null;
        channel = null;
        world = null;
        if (message != null) say(message);
    }

    /** Found by type so it does not depend on the field's name. */
    private static Channel findChannel(Object networkManager) throws IllegalAccessException {
        for (Field f : networkManager.getClass().getDeclaredFields()) {
            if (Channel.class.isAssignableFrom(f.getType())) {
                f.setAccessible(true);
                Channel candidate = (Channel) f.get(networkManager);
                if (candidate != null) return candidate;
            }
        }
        throw new IllegalStateException("network channel not found");
    }

    /** Copies packet values as they pass, then hands every packet on unchanged. */
    private static final class Tap extends ChannelDuplexHandler {
        private final RecordingEvents events;

        Tap(RecordingEvents events) {
            this.events = events;
        }

        @Override
        public void channelRead(ChannelHandlerContext ctx, Object msg) throws Exception {
            try {
                if (msg instanceof S12PacketEntityVelocity) {
                    S12PacketEntityVelocity p = (S12PacketEntityVelocity) msg;
                    int x = p.getMotionX(), y = p.getMotionY(), z = p.getMotionZ();
                    events.add("velocity", ",\"id\":" + p.getEntityID()
                            + ",\"raw\":[" + x + "," + y + "," + z + "]"
                            + ",\"v\":[" + x / 8000.0 + "," + y / 8000.0 + "," + z / 8000.0 + "]");
                } else if (msg instanceof S27PacketExplosion) {
                    S27PacketExplosion p = (S27PacketExplosion) msg;
                    events.add("explosion", ",\"pos\":" + vec(p.getX(), p.getY(), p.getZ()) + ",\"strength\":" + p.getStrength()
                            + ",\"v\":" + vec(p.func_149149_c(), p.func_149144_d(), p.func_149147_e()));
                } else if (msg instanceof S19PacketEntityStatus) {
                    S19PacketEntityStatus p = (S19PacketEntityStatus) msg;
                    if (p.getOpCode() == 2) {
                        events.add("hurt", ",\"id\":" + packetEntityId(p));
                    }
                }
            } catch (Exception e) {
                events.add("capture_error", ",\"direction\":\"inbound\"");
            }
            super.channelRead(ctx, msg);
        }

        @Override
        public void write(ChannelHandlerContext ctx, Object msg, ChannelPromise promise) throws Exception {
            try {
                if (msg instanceof C02PacketUseEntity) {
                    C02PacketUseEntity p = (C02PacketUseEntity) msg;
                    if (p.getAction() == C02PacketUseEntity.Action.ATTACK) {
                        events.add("attack", ",\"target\":" + packetEntityId(p));
                    }
                } else if (msg instanceof C0BPacketEntityAction) {
                    events.add("action", ",\"action\":\"" + ((C0BPacketEntityAction) msg).getAction() + "\"");
                }
            } catch (Exception e) {
                events.add("capture_error", ",\"direction\":\"outbound\"");
            }
            super.write(ctx, msg, promise);
        }
        // These packets expose entity IDs only through world lookups or their wire format.
        private static int packetEntityId(Packet<?> packet) throws IOException {
            PacketBuffer buffer = new PacketBuffer(Unpooled.buffer());
            try {
                packet.writePacketData(buffer);
                if (packet instanceof S19PacketEntityStatus) return buffer.readInt();
                return buffer.readVarIntFromBuffer();
            } finally {
                buffer.release();
            }
        }
    }

    private void writeTick(EntityPlayerSP me) {
        GameSettings k = mc.gameSettings;
        NetworkPlayerInfo info = mc.getNetHandler().getPlayerInfo(me.getUniqueID());
        StringBuilder s = new StringBuilder();
        s.append(",\"tick\":").append(tick)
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
         .append(",\"armor\":").append(me.getTotalArmorValue())
         .append(",\"item\":").append(heldItem(me))
         .append(",\"others\":[");
        boolean first = true;
        for (EntityPlayer p : mc.theWorld.playerEntities) {
            if (p == me || me.getDistanceToEntity(p) > 16) continue;
            if (!first) s.append(',');
            s.append(player(p));
            first = false;
        }
        events.add("tick", s.append(']').toString());
    }

    /** Numbers only: no player names are stored. */
    private static String player(EntityPlayer p) {
        return "{\"id\":" + p.getEntityId() + ",\"pos\":" + vec(p.posX, p.posY, p.posZ)
                + ",\"yaw\":" + p.rotationYaw + ",\"headYaw\":" + p.rotationYawHead + ",\"pitch\":" + p.rotationPitch
                + ",\"ground\":" + p.onGround + ",\"sprinting\":" + p.isSprinting() + ",\"blocking\":" + p.isBlocking()
                + ",\"swinging\":" + p.isSwingInProgress + ",\"hurt\":" + p.hurtTime + "}";
    }

    private static int heldItem(EntityPlayer player) {
        ItemStack item = player.getHeldItem();
        return item == null ? 0 : Item.getIdFromItem(item.getItem());
    }

    private static String vec(double x, double y, double z) {
        return String.format(Locale.ROOT, "[%.5f,%.5f,%.5f]", x, y, z);
    }

    private void say(String text) {
        if (mc.thePlayer != null) mc.thePlayer.addChatMessage(new ChatComponentText("[Recorder] " + text));
    }
}
