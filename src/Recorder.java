package com.example;

import java.io.BufferedWriter;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.OutputStreamWriter;
import java.io.Writer;
import java.lang.reflect.Field;
import java.net.InetSocketAddress;
import java.util.Locale;

import com.google.gson.JsonObject;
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
import net.minecraft.entity.Entity;
import net.minecraft.entity.player.EntityPlayer;
import net.minecraft.item.Item;
import net.minecraft.item.ItemStack;
import net.minecraft.network.Packet;
import net.minecraft.network.PacketBuffer;
import net.minecraft.network.play.client.C02PacketUseEntity;
import net.minecraft.network.play.client.C03PacketPlayer;
import net.minecraft.network.play.client.C07PacketPlayerDigging;
import net.minecraft.network.play.client.C08PacketPlayerBlockPlacement;
import net.minecraft.network.play.client.C09PacketHeldItemChange;
import net.minecraft.network.play.client.C0APacketAnimation;
import net.minecraft.network.play.client.C0BPacketEntityAction;
import net.minecraft.network.play.server.S06PacketUpdateHealth;
import net.minecraft.network.play.server.S0BPacketAnimation;
import net.minecraft.network.play.server.S12PacketEntityVelocity;
import net.minecraft.network.play.server.S14PacketEntity;
import net.minecraft.network.play.server.S18PacketEntityTeleport;
import net.minecraft.network.play.server.S19PacketEntityHeadLook;
import net.minecraft.network.play.server.S1CPacketEntityMetadata;
import net.minecraft.network.play.server.S20PacketEntityProperties;
import net.minecraft.entity.DataWatcher;
import net.minecraft.entity.SharedMonsterAttributes;
import net.minecraft.entity.ai.attributes.AttributeModifier;
import net.minecraft.network.play.server.S19PacketEntityStatus;
import net.minecraft.network.play.server.S27PacketExplosion;
import net.minecraft.network.play.server.S2FPacketSetSlot;
import net.minecraft.util.AxisAlignedBB;
import net.minecraft.util.ChatComponentText;
import net.minecraft.util.MovingObjectPosition;
import net.minecraft.util.Vec3;
import net.minecraftforge.common.MinecraftForge;
import net.minecraftforge.fml.client.registry.ClientRegistry;
import net.minecraftforge.fml.common.Mod;
import net.minecraftforge.fml.common.event.FMLInitializationEvent;
import net.minecraftforge.fml.common.eventhandler.SubscribeEvent;
import net.minecraftforge.fml.common.gameevent.InputEvent;
import net.minecraftforge.fml.common.gameevent.TickEvent;
import org.lwjgl.input.Keyboard;
import org.lwjgl.input.Mouse;

/** Read-only: writes what the client sees to a file. It never presses keys or sends packets. */
@Mod(modid = "combatrecorder", version = "0.2", clientSideOnly = true)
public class Recorder {

    private static final String HANDLER = "combatrecorder";
    private static Recorder instance;
    private final Minecraft mc = Minecraft.getMinecraft();
    private final KeyBinding key = new KeyBinding("Start/stop recording", Keyboard.KEY_J, "CombatRecorder");
    private RecordingEvents events;
    private Writer out;
    private Channel channel;
    private WorldClient world;
    private int playerId;
    private int tick;
    private boolean timing;
    private Tap tap;
    private RoundInputStats roundInput;
    final RoundClient rounds = new RoundClient();

    @Mod.EventHandler
    public void init(FMLInitializationEvent event) {
        instance = this;
        ClientRegistry.registerKeyBinding(key);
        MinecraftForge.EVENT_BUS.register(this);
    }

    @SubscribeEvent
    public void onKey(InputEvent.KeyInputEvent event) {
        if (key.isPressed()) {
            if (out == null) start(); else stop("manual", "Recording saved");
        } else {
            recordInput(Keyboard.getEventKey(), Keyboard.getEventKeyState(), "keyboard", "");
        }
    }

    @SubscribeEvent
    public void onMouse(InputEvent.MouseInputEvent event) {
        int button = Mouse.getEventButton();
        if (button >= 0 && timing && events != null) {
            recordInput(button - 100, Mouse.getEventButtonState(), "mouse",
                    ",\"device_event_ns\":" + Mouse.getEventNanoseconds());
        }
    }

    private void recordInput(int code, boolean down, String device, String deviceTime) {
        if (!timing || events == null || code == 0) return;
        GameSettings keys = mc.gameSettings;
        if (code == keys.keyBindAttack.getKeyCode()) recordInputEdge("attack", down, device, deviceTime);
        if (code == keys.keyBindUseItem.getKeyCode()) recordInputEdge("use", down, device, deviceTime);
        if (code == keys.keyBindJump.getKeyCode()) recordInputEdge("jump", down, device, deviceTime);
        if (code == keys.keyBindSprint.getKeyCode()) recordInputEdge("sprint", down, device, deviceTime);
        if (code == keys.keyBindSneak.getKeyCode()) recordInputEdge("sneak", down, device, deviceTime);
    }

    private void recordInputEdge(String binding, boolean down, String device, String deviceTime) {
        if (roundInput != null && down && "attack".equals(binding)) {
            roundInput.presses++;
            roundInput.lastPress = tick;
        }
        events.add("input", ",\"tick\":" + tick + ",\"binding\":\"" + binding + "\""
                + ",\"down\":" + down + ",\"device\":\"" + device + "\"" + deviceTime
                + (down && "attack".equals(binding) ? targetingSnapshot(true) : ""));
    }

    /** Samples the existing cache without performing a new pick. */
    private String targetingSnapshot(boolean includeLiveLook) {
        Entity viewer = mc.getRenderViewEntity();
        if (viewer == null || mc.theWorld == null) return "";
        MovingObjectPosition pick = mc.objectMouseOver;
        Vec3 eye = viewer.getPositionEyes(1.0F);
        StringBuilder fields = new StringBuilder(",\"aim\":{\"viewer\":").append(viewer.getEntityId())
                .append(",\"eye\":").append(exactVector(eye))
                .append(",\"yaw\":").append(viewer.rotationYaw)
                .append(",\"headYaw\":").append(viewer.getRotationYawHead())
                .append(",\"pitch\":").append(viewer.rotationPitch)
                .append(",\"focus\":").append(mc.inGameHasFocus)
                .append(",\"gui\":").append(mc.currentScreen != null)
                .append(",\"players\":[");
        boolean first = true;
        for (EntityPlayer player : mc.theWorld.playerEntities) {
            if (player == viewer || viewer.getDistanceSqToEntity(player) > 64.0) continue;
            AxisAlignedBB bounds = player.getEntityBoundingBox();
            if (!first) fields.append(',');
            first = false;
            fields.append("{\"id\":").append(player.getEntityId())
                    .append(",\"box\":[[").append(bounds.minX).append(',').append(bounds.minY).append(',')
                    .append(bounds.minZ).append("],[").append(bounds.maxX).append(',').append(bounds.maxY)
                    .append(',').append(bounds.maxZ).append("]],\"pickable\":")
                    .append(player.canBeCollidedWith() && !player.isSpectator()).append('}');
        }
        fields.append(']');
        fields.append(",\"cached\":");
        if (pick == null) {
            fields.append("null");
        } else {
            fields.append("{\"kind\":\"").append(pick.typeOfHit).append('\"');
            if (pick.entityHit != null) fields.append(",\"id\":").append(pick.entityHit.getEntityId());
            if (pick.hitVec != null) fields.append(",\"point\":").append(exactVector(pick.hitVec));
            fields.append('}');
        }
        if (includeLiveLook) {
            fields.append(",\"look\":").append(exactVector(viewer.getLook(1.0F)));
        }
        return fields.append('}').toString();
    }

    private static String exactVector(Vec3 vector) {
        return "[" + vector.xCoord + "," + vector.yCoord + "," + vector.zCoord + "]";
    }

    @SubscribeEvent
    public void onTick(TickEvent.ClientTickEvent event) {
        if (event.phase == TickEvent.Phase.START) rounds.tick(mc, this);
        if (out == null || (event.phase == TickEvent.Phase.START && !timing)) return;
        if (mc.thePlayer == null || mc.thePlayer.getEntityId() != playerId
                || mc.theWorld != world || mc.getNetHandler() == null || !channel.isOpen()) {
            stop("player_or_connection_changed", null);
            return;
        }
        if (event.phase == TickEvent.Phase.START) {
            events.add("tick_start", ",\"tick\":" + tick
                    + ",\"use\":" + mc.gameSettings.keyBindUseItem.isKeyDown()
                    + ",\"blocking\":" + mc.thePlayer.isBlocking()
                    + ",\"jump_state\":{\"position\":" + exactVector(
                            new Vec3(mc.thePlayer.posX, mc.thePlayer.posY, mc.thePlayer.posZ))
                    + ",\"motion\":" + exactVector(new Vec3(
                            mc.thePlayer.motionX, mc.thePlayer.motionY, mc.thePlayer.motionZ))
                    + ",\"ground\":" + mc.thePlayer.onGround
                    + ",\"held\":" + mc.gameSettings.keyBindJump.isKeyDown() + "}"
                    + ",\"own_sprint\":" + mc.thePlayer.isSprinting()
                    + ",\"own_sprint_timer\":" + mc.thePlayer.sprintingTicksLeft
                    + ",\"own_move_speed\":" + mc.thePlayer.getEntityAttribute(SharedMonsterAttributes.movementSpeed).getAttributeValue()
                    + itemUseIdentity(mc.thePlayer) + targetingSnapshot(false));
            return;
        }
        try {
            if (roundInput != null) roundInput.sample(mc.thePlayer, mc.gameSettings, tick,
                    tap == null ? Long.MIN_VALUE : tap.lastOwnVelocity);
            writeTick(mc.thePlayer);
            events.drainTo(out);
            tick++;
        } catch (IOException e) {
            stop("write_error", "Recording failed: " + e.getMessage());
        }
    }

    void roundMarker(String type, JsonObject state) {
        if (events != null) events.add(type, ",\"tick\":" + tick + ",\"round\":" + state);
    }

    void roundInputMarker(String type, JsonObject state) {
        if ("round_start".equals(type)) {
            roundInput = new RoundInputStats(state.get("bot").getAsBoolean(), state.get("opponent").getAsString());
        } else if ("round_end".equals(type) || "round_stop".equals(type)) {
            if (roundInput != null) {
                JsonObject summary = roundInput.summary();
                if (events != null) events.add("round_input_summary", ",\"tick\":" + tick
                        + ",\"round\":" + state + ",\"input_summary\":" + summary);
            }
            roundInput = null;
        }
    }

    void policyDecision(String version, boolean reset, double[] input, float[] features,
                        double[] draws, int[] choices) {
        policyDecision(version, reset, input, features, draws, choices, Long.MIN_VALUE);
    }

    void policyDecision(String version, boolean reset, double[] input, float[] features,
                        double[] draws, int[] choices, long decisionNs) {
        if (events == null) return;
        if (roundInput != null && roundInput.bot && RoundClient.isV2(version)) {
            roundInput.presses += choices[6];
            roundInput.lastPress = tick;
        }
        events.add("policy_decision", ",\"tick\":" + tick + ",\"policy\":\"" + version + "\""
                + ",\"reset\":" + reset + ",\"input\":" + java.util.Arrays.toString(input)
                + ",\"features\":" + java.util.Arrays.toString(features) + ",\"choices\":"
                + java.util.Arrays.toString(choices)
                + (decisionNs == Long.MIN_VALUE ? "" : ",\"decision_elapsed_ns\":" + events.elapsedAt(decisionNs))
                + (draws == null ? "" : ",\"draws\":" + java.util.Arrays.toString(draws)));
    }

    static Recorder instance() { return instance; }

    boolean recording() { return out != null; }

    void flushRecording() throws IOException {
        if (out == null) throw new IllegalStateException("No active recorder to flush");
        events.drainTo(out);
        out.flush();
    }

    void start() {
        if (mc.thePlayer == null || mc.theWorld == null || mc.getNetHandler() == null) return;
        if (mc.getCurrentServerData() != null && CompMcScope.server(mc.getCurrentServerData().serverIP)) {
            say("Recording is disabled on CompMC.net pending separate permission.");
            return;
        }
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
            if (isManagedRoundSocket(channel)) server = "127.0.0.1:" + ((InetSocketAddress) channel.remoteAddress()).getPort();
            timing = server.matches("(?i)(localhost|127[.]0[.]0[.]1)(:[0-9]+)?");
            events.add("start", ",\"schema\":2,\"me\":" + playerId + ",\"server\":" + new JsonPrimitive(server)
                    + (timing ? ",\"timing\":true,\"aim_samples\":true,\"aim_cache_at_start\":true" : ""));
            channel.pipeline().addBefore("packet_handler", HANDLER, tap = new Tap(events, timing, playerId));
            say("Recording to " + file.getName());
        } catch (Exception e) {
            stop("start_error", "Could not start: " + e);
        }
    }

    void stop(String reason, String message) {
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
        tap = null;
        roundInput = null;
        channel = null;
        world = null;
        if (message != null) say(message);
    }

    static boolean isLabSocket(Channel channel) {
        return isManagedRoundSocket(channel) && ((InetSocketAddress) channel.remoteAddress()).getPort() == 25565;
    }

    static boolean isManagedRoundSocket(Channel channel) {
        if (channel == null || !channel.isOpen() || !(channel.remoteAddress() instanceof InetSocketAddress)) return false;
        InetSocketAddress address = (InetSocketAddress) channel.remoteAddress();
        int port = address.getPort();
        return (port == 25565 || port == 25566 || port == 25567) && address.getAddress() != null
                && "127.0.0.1".equals(address.getAddress().getHostAddress());
    }

    /** Found by type so it does not depend on the field's name. */
    static Channel findChannel(Object networkManager) throws IllegalAccessException {
        for (Field f : networkManager.getClass().getDeclaredFields()) {
            if (Channel.class.isAssignableFrom(f.getType())) {
                f.setAccessible(true);
                Channel candidate = (Channel) f.get(networkManager);
                if (candidate != null) return candidate;
            }
        }
        throw new IllegalStateException("network channel not found");
    }

    private static final class RoundInputStats {
        final boolean bot, countPresses;
        final long startNs = System.nanoTime();
        int presses, lastPress = -100, lastRelease = -100, wCandidates, jumpCandidates;
        double jumpReceiptMs;
        boolean previousGround, previousForward, sampled;

        RoundInputStats(boolean bot, String opponent) {
            this.bot = bot;
            this.countPresses = !bot || opponent.startsWith("v2");
        }

        void sample(EntityPlayerSP player, GameSettings keys, int tick, long velocityReceipt) {
            boolean forward = keys.keyBindForward.isKeyDown();
            if (sampled && previousForward && !forward) lastRelease = tick;
            if (sampled && !previousForward && forward && tick - lastRelease <= 3
                    && Math.abs(lastPress - lastRelease) <= 2) wCandidates++;
            long receiptDelta = System.nanoTime() - velocityReceipt;
            if (sampled && previousGround && !player.onGround && keys.keyBindJump.isKeyDown()
                    && player.motionY > 0 && velocityReceipt >= startNs && receiptDelta >= 0 && receiptDelta <= 150_000_000) {
                jumpCandidates++;
                jumpReceiptMs += receiptDelta / 1_000_000.;
            }
            sampled = true;
            previousGround = player.onGround;
            previousForward = forward;
        }

        double cps() { return presses / Math.max(.05, (System.nanoTime() - startNs) / 1e9); }

        JsonObject summary() {
            JsonObject fields = new JsonObject();
            if (countPresses) {
                fields.addProperty(bot ? "v2_requested_presses" : "physical_attack_down_edges", presses);
                fields.addProperty("window_cps", cps());
            }
            fields.addProperty("w_tap_candidates", wCandidates);
            fields.addProperty("jump_candidates_after_wire_receipt", jumpCandidates);
            if (jumpCandidates > 0) fields.addProperty("mean_receipt_to_jump_sample_ms", jumpReceiptMs / jumpCandidates);
            return fields;
        }
    }

    /** Copies packet values as they pass, then hands every packet on unchanged. */
    private static final class Tap extends ChannelDuplexHandler {
        private final RecordingEvents events;

        private final boolean timing;

        private final int ownId;
        volatile long lastOwnVelocity = Long.MIN_VALUE;

        Tap(RecordingEvents events, boolean timing, int playerId) {
            this.events = events;
            this.timing = timing;
            this.ownId = playerId;
        }

        @Override
        public void channelRead(ChannelHandlerContext ctx, Object msg) throws Exception {
            try {
                if (timing && msg instanceof S06PacketUpdateHealth) {
                    events.add("health_receive", ",\"health\":" + ((S06PacketUpdateHealth) msg).getHealth());
                } else if (timing && msg instanceof S2FPacketSetSlot) {
                    S2FPacketSetSlot slot = (S2FPacketSetSlot) msg;
                    if (slot.func_149175_c() == 0 && slot.func_149173_d() >= 36 && slot.func_149173_d() <= 44) {
                        events.add("hotbar_slot_receive", ",\"slot\":" + (slot.func_149173_d() - 36)
                                + ",\"stack\":" + stackState(slot.func_149174_e()));
                    }
                } else if (msg instanceof S12PacketEntityVelocity) {
                    S12PacketEntityVelocity p = (S12PacketEntityVelocity) msg;
                    if (timing && p.getEntityID() == ownId) lastOwnVelocity = System.nanoTime();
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
                } else if (timing) {
                    recordTrackingPacket(msg);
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
                } else if (timing) {
                    recordTimingPacket(msg);
                }
            } catch (Exception e) {
                events.add("capture_error", ",\"direction\":\"outbound\"");
            }
            super.write(ctx, msg, promise);
        }
        private void recordTrackingPacket(Object msg) throws IOException {
            if (msg instanceof S0BPacketAnimation) {
                S0BPacketAnimation p = (S0BPacketAnimation) msg;
                if (p.getAnimationType() == 0) {
                    events.add("swing_receive", ",\"id\":" + p.getEntityID());
                }
            } else if (msg instanceof S1CPacketEntityMetadata) {
                S1CPacketEntityMetadata p = (S1CPacketEntityMetadata) msg;
                if (p.func_149376_c() == null) return;
                for (DataWatcher.WatchableObject obj : p.func_149376_c()) {
                    if (obj.getDataValueId() == 0 && obj.getObject() instanceof Byte) {
                        int flags = ((Byte) obj.getObject()) & 255;
                        events.add("track_entity_flags", ",\"id\":" + p.getEntityId() + ",\"flags\":" + flags);
                    }
                }
            } else if (msg instanceof S20PacketEntityProperties) {
                S20PacketEntityProperties p = (S20PacketEntityProperties) msg;
                if (p.getEntityId() != ownId) return;
                for (S20PacketEntityProperties.Snapshot snapshot : p.func_149441_d()) {
                    if (!"generic.movementSpeed".equals(snapshot.func_151409_a())) continue;
                    boolean sprint = false;
                    for (AttributeModifier mod : snapshot.func_151408_c()) {
                        if ("662a6b8d-da3e-4c1c-8813-96ea6097278d".equals(mod.getID().toString())) sprint = true;
                    }
                    events.add("own_speed_receive", ",\"id\":" + ownId + ",\"base\":" + snapshot.func_151410_b()
                            + ",\"sprint_modifier\":" + sprint);
                }
            } else if (msg instanceof S14PacketEntity) {
                S14PacketEntity p = (S14PacketEntity) msg;
                String look = p.func_149060_h() ? ",\"look\":[" + p.func_149066_f() + "," + p.func_149063_g() + "]" : "";
                events.add("track_relative", ",\"id\":" + packetEntityId(p)
                        + ",\"delta\":[" + p.func_149062_c() + "," + p.func_149061_d() + "," + p.func_149064_e() + "]"
                        + ",\"ground\":" + p.getOnGround() + look);
            } else if (msg instanceof S18PacketEntityTeleport) {
                S18PacketEntityTeleport p = (S18PacketEntityTeleport) msg;
                events.add("track_absolute", ",\"id\":" + p.getEntityId()
                        + ",\"position\":[" + p.getX() + "," + p.getY() + "," + p.getZ() + "]"
                        + ",\"look\":[" + p.getYaw() + "," + p.getPitch() + "],\"ground\":" + p.getOnGround());
            } else if (msg instanceof S19PacketEntityHeadLook) {
                S19PacketEntityHeadLook p = (S19PacketEntityHeadLook) msg;
                events.add("track_head", ",\"id\":" + packetEntityId(p) + ",\"yaw\":" + p.getYaw());
            }
        }

        private void recordTimingPacket(Object msg) {
            if (msg instanceof C03PacketPlayer) {
                C03PacketPlayer p = (C03PacketPlayer) msg;
                String fields = ",\"ground\":" + p.isOnGround();
                if (p.isMoving()) fields += ",\"reported_pos\":[" + p.getPositionX() + ","
                        + p.getPositionY() + "," + p.getPositionZ() + "]";
                if (p.getRotating()) fields += ",\"yaw\":" + p.getYaw() + ",\"pitch\":" + p.getPitch();
                events.add("move_send", fields);
            } else if (msg instanceof C0APacketAnimation) {
                events.add("swing_send", "");
            } else if (msg instanceof C09PacketHeldItemChange) {
                events.add("slot_send", ",\"slot\":" + ((C09PacketHeldItemChange) msg).getSlotId());
            } else if (msg instanceof C08PacketPlayerBlockPlacement) {
                events.add("use_send", ",\"stack\":" + stackState(((C08PacketPlayerBlockPlacement) msg).getStack()));
            } else if (msg instanceof C07PacketPlayerDigging
                    && ((C07PacketPlayerDigging) msg).getStatus() == C07PacketPlayerDigging.Action.RELEASE_USE_ITEM) {
                events.add("release_send", "");
            }
        }

    }

    // These packets expose entity IDs only through world lookups or their wire format.
    static int packetEntityId(Packet<?> packet) throws IOException {
        PacketBuffer buffer = new PacketBuffer(Unpooled.buffer());
        try {
            packet.writePacketData(buffer);
            if (packet instanceof S19PacketEntityStatus) return buffer.readInt();
            return buffer.readVarIntFromBuffer();
        } finally {
            buffer.release();
        }
    }

    private static String stackState(ItemStack stack) {
        return stack == null ? "null" : "{\"item\":" + Item.getIdFromItem(stack.getItem())
                + ",\"damage\":" + stack.getItemDamage() + ",\"count\":" + stack.stackSize + "}";
    }

    private static String itemUseIdentity(EntityPlayerSP me) {
        ItemStack held = me.getHeldItem(), active = me.getItemInUse();
        return ",\"selected_slot\":" + me.inventory.currentItem
                + ",\"held_stack\":" + stackState(held)
                + ",\"active_stack_matches_held\":" + (active != null && held == active);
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
         .append(",\"sneak\":").append(k.keyBindSneak.isKeyDown())
         .append(",\"attack\":").append(k.keyBindAttack.isKeyDown())
         .append(",\"use\":").append(k.keyBindUseItem.isKeyDown())
         .append("}");
        if (me.movementInput != null) {
            s.append(",\"move_input\":{\"forward\":").append(me.movementInput.moveForward)
             .append(",\"strafe\":").append(me.movementInput.moveStrafe)
             .append(",\"jump\":").append(me.movementInput.jump)
             .append(",\"sneak\":").append(me.movementInput.sneak).append('}');
        }
        if (timing) s.append(itemUseIdentity(me));
        s.append(",\"using_item\":").append(me.isUsingItem())
         .append(",\"item_use_ticks\":").append(me.getItemInUseCount())
         .append(",\"me\":").append(player(me))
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
                + ",\"sneaking\":" + p.isSneaking()
                + ",\"swinging\":" + p.isSwingInProgress + ",\"swingProgress\":" + p.swingProgress
                + ",\"hurt\":" + p.hurtTime + "}";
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
