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
import net.minecraft.network.EnumConnectionState;
import net.minecraft.network.EnumPacketDirection;
import net.minecraft.network.play.server.S21PacketChunkData;
import net.minecraft.network.play.server.S22PacketMultiBlockChange;
import net.minecraft.network.play.server.S23PacketBlockChange;
import net.minecraft.network.play.server.S26PacketMapChunkBulk;
import net.minecraftforge.client.event.RenderGameOverlayEvent;
import net.minecraftforge.event.entity.living.LivingEvent.LivingJumpEvent;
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
@Mod(modid = "combatrecorder", version = "0.3", clientSideOnly = true)
public class Recorder {

    private static final String HANDLER = "combatrecorder";
    private static Recorder instance;
    private final Minecraft mc = Minecraft.getMinecraft();
    private final KeyBinding key = new KeyBinding("Start/stop recording", Keyboard.KEY_J, "CombatRecorder");
    private RecordingEvents events;
    private Writer out;
    private CompressedRecording compressed;
    private UnifiedCapture unified;
    private WorldClient privateMatchWorld;
    private JsonObject privateRound;
    private boolean privateRecording;
    private long privateGeneration;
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
            if (!recording()) start(); else stop("manual", "Recording stopped");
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
        if (compressed != null && compressed.done() && !recording()) {
            say(compressed.failure == null ? "Saved " + compressed.file.getName()
                    : "Incomplete recording: " + compressed.failure);
            compressed = null;
        }
        if (!recording() || (event.phase == TickEvent.Phase.START && !timing)) return;
        if (events.finished()) {
            stop("capture_finished", null);
            return;
        }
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
            if (unified != null) unified.tick(mc, tick);
            if (out != null) events.drainTo(out);
            tick++;
        } catch (IOException | RuntimeException e) {
            if (events != null) events.add("capture_gap", ",\"reason\":\"snapshot_failed\"");
            stop("write_error", "Recording failed: " + e.getMessage());
        }
    }

    void roundMarker(String type, JsonObject state) {
        if (events != null) events.add(type, ",\"tick\":" + tick
                + (unifiedRecording() ? ",\"source\":\"" + (privateRecording ? "client_inferred" : "localhost_round_marker") + "\"" : "")
                + ",\"round\":" + state);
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

    void modelInput(String name, String checkpoint, boolean sampled, long at, int terrainWidth,
                    float[] features, int[] requested, int[] submitted, float yaw, float pitch, int targetId) {
        if (!unifiedRecording()) return;
        events.add("policy_inputs_submitted", ",\"tick\":" + tick + ",\"policy\":" + new JsonPrimitive(name)
                + (checkpoint == null ? "" : ",\"checkpoint_sha256\":" + new JsonPrimitive(checkpoint))
                + ",\"sampled\":" + sampled + ",\"target_id\":" + targetId
                + ",\"decision_elapsed_ns\":" + events.elapsedAt(at)
                + ",\"requested\":" + java.util.Arrays.toString(requested)
                + ",\"submitted\":" + java.util.Arrays.toString(submitted)
                + ",\"yaw\":" + yaw + ",\"pitch\":" + pitch
                + ",\"available_cps_before\":" + (int) features[59] + ",\"cps_limit\":" + (int) features[61]
                + ",\"tick_press_ceiling\":" + (int) features[62]
                + ",\"remaining_after_submission\":" + ((int) features[59] - submitted[6])
                + ",\"terrain_feature_width\":" + terrainWidth
                + ",\"terrain_features_from\":" + (features.length - terrainWidth));
    }

    @SubscribeEvent
    public void onJump(LivingJumpEvent event) {
        if (unifiedRecording() && event.entityLiving == mc.thePlayer) {
            EntityPlayerSP player = mc.thePlayer;
            events.add("local_jump_observed", ",\"tick\":" + tick + ",\"sprinting\":" + player.isSprinting()
                    + ",\"motion\":" + exactVector(new Vec3(player.motionX, player.motionY, player.motionZ)));
        }
    }

    static Recorder instance() { return instance; }

    boolean recording() { return events != null; }

    boolean unifiedRecording() { return recording() && unified != null; }

    @SubscribeEvent
    public void recordingHud(RenderGameOverlayEvent.Post event) {
        if (event.type != RenderGameOverlayEvent.ElementType.ALL) return;
        String label = recording() ? "REC" : compressed == null ? null
                : compressed.failure == null ? "REC saving" : "REC incomplete";
        if (label != null) {
            int x = event.resolution.getScaledWidth() - mc.fontRendererObj.getStringWidth(label) - 5;
            mc.fontRendererObj.drawStringWithShadow(label, x, 5, 0xff6060);
        }
    }

    void privateMatch(WorldClient activeWorld, long generation, boolean transition, JsonObject state, String outcome) {
        if (privateRecording && activeWorld != privateMatchWorld) {
            privateRoundEnd(outcome, "duel_scope_ended");
            stop("private_duel_ended", null);
        }
        if (activeWorld == null) privateRound = null;
        else if (privateRecording && generation != privateGeneration) {
            if (transition) privateRoundEnd(outcome, "announced_death");
        } else if (privateRecording && !transition && privateRound == null) {
            roundMarker("round_start", state);
        }
        privateGeneration = generation;
        privateMatchWorld = activeWorld;
        privateRound = transition ? null : state;
    }

    private void privateRoundEnd(String outcome, String boundary) {
        if (privateRound == null) return;
        JsonObject end = new com.google.gson.JsonParser().parse(privateRound.toString()).getAsJsonObject();
        end.addProperty("boundary", boundary);
        if (outcome != null) end.addProperty("outcome", outcome);
        roundMarker("round_end", end);
        privateRound = null;
    }

    void flushRecording() throws IOException {
        if (out == null) throw new IllegalStateException("No active recorder to flush");
        events.drainTo(out);
        out.flush();
    }

    void start() {
        if (mc.thePlayer == null || mc.theWorld == null || mc.getNetHandler() == null) return;
        if (recording()) return;
        if (compressed != null) {
            say("Wait for the previous recording to finish saving");
            return;
        }
        boolean compmc = mc.getCurrentServerData() != null && CompMcScope.server(mc.getCurrentServerData().serverIP);
        if (compmc && (mc.theWorld != privateMatchWorld || privateRound == null)) {
            say("Enter the confirmed authorized private duel before pressing J");
            return;
        }
        try {
            channel = findChannel(mc.getNetHandler().getNetworkManager());
            File dir = new File(mc.mcDataDir, "combat-recordings");
            dir.mkdirs();
            boolean local = mc.isSingleplayer() || isLoopback(channel);
            boolean extended = compmc || local && (Boolean.getBoolean("swordbot.recorder.unified")
                    || Recorder.class.getResource("/assets/swordbot/unified-recorder") != null
                    || Recorder.class.getResource("/assets/swordbot/compmc-private-duel") != null);
            world = mc.theWorld;
            privateRecording = compmc;
            events = extended ? new RecordingEvents(8 * 1024 * 1024) : new RecordingEvents();
            File file;
            if (extended) {
                unified = new UnifiedCapture(world, events);
                compressed = new CompressedRecording(dir, events);
                file = compressed.file;
            } else {
                file = File.createTempFile(System.currentTimeMillis() + "-", ".jsonl", dir);
                out = new BufferedWriter(new OutputStreamWriter(new FileOutputStream(file), "UTF-8"));
            }
            playerId = mc.thePlayer.getEntityId();
            tick = 0;
            String server = mc.getCurrentServerData() == null ? "singleplayer" : mc.getCurrentServerData().serverIP;
            if (isManagedRoundSocket(channel)) server = "127.0.0.1:" + ((InetSocketAddress) channel.remoteAddress()).getPort();
            timing = extended || server.matches("(?i)(localhost|127[.]0[.]0[.]1)(:[0-9]+)?");
            events.add("start", ",\"schema\":" + (extended ? 3 : 2) + ",\"me\":" + playerId
                    + ",\"server\":" + new JsonPrimitive(server)
                    + (extended ? ",\"source\":\"client_observation\",\"scope\":\""
                            + (compmc ? "authorized_private_duel" : "local") + "\"" : "")
                    + (timing ? ",\"timing\":true,\"aim_samples\":true,\"aim_cache_at_start\":true" : ""));
            if (privateRecording) roundMarker("round_resume", privateRound);
            String before = compmc && channel.pipeline().get("swordbot_compmc_match") != null
                    ? "swordbot_compmc_match" : "packet_handler";
            channel.pipeline().addBefore(before, HANDLER, tap = new Tap(events, timing, playerId, unified, mc));
            say("Recording to " + file.getName());
        } catch (Exception e) {
            stop("start_error", "Could not start: " + e);
        }
    }

    void stop(String reason, String message) {
        if (events != null) events.finish(reason);
        if (unified != null) unified.close();
        unified = null;
        privateRecording = false;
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

    private static boolean isLoopback(Channel channel) {
        if (channel == null || !(channel.remoteAddress() instanceof InetSocketAddress)) return false;
        InetSocketAddress address = (InetSocketAddress) channel.remoteAddress();
        return address.getAddress() != null && address.getAddress().isLoopbackAddress();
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
        private final UnifiedCapture capture;
        private final Minecraft mc;
        volatile long lastOwnVelocity = Long.MIN_VALUE;

        Tap(RecordingEvents events, boolean timing, int playerId, UnifiedCapture capture, Minecraft mc) {
            this.events = events;
            this.timing = timing;
            this.ownId = playerId;
            this.capture = capture;
            this.mc = mc;
        }

        @Override
        public void channelRead(ChannelHandlerContext ctx, Object msg) throws Exception {
            try {
                if (capture != null) packet(msg, EnumPacketDirection.CLIENTBOUND);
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
            if (capture == null || events.finished()) return;
            if (msg instanceof S21PacketChunkData) {
                S21PacketChunkData chunk = (S21PacketChunkData) msg;
                mc.addScheduledTask(() -> capture.refreshChunk(chunk.getChunkX(), chunk.getChunkZ()));
            } else if (msg instanceof S26PacketMapChunkBulk) {
                S26PacketMapChunkBulk bulk = (S26PacketMapChunkBulk) msg;
                mc.addScheduledTask(() -> {
                    for (int i = 0; i < bulk.getChunkCount(); i++) capture.refreshChunk(bulk.getChunkX(i), bulk.getChunkZ(i));
                });
            }
        }

        @Override
        public void write(ChannelHandlerContext ctx, Object msg, ChannelPromise promise) throws Exception {
            try {
                if (capture != null) packet(msg, EnumPacketDirection.SERVERBOUND);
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
        private void packet(Object msg, EnumPacketDirection direction) {
            if (!(msg instanceof Packet)) return;
            Integer id = EnumConnectionState.PLAY.getPacketId(direction, (Packet<?>) msg);
            if (id == null) return;
            String fields = ",\"direction\":\"" + direction + "\",\"protocol_id\":" + id;
            if (msg instanceof S21PacketChunkData) {
                S21PacketChunkData chunk = (S21PacketChunkData) msg;
                fields += ",\"chunk_x\":" + chunk.getChunkX() + ",\"chunk_z\":" + chunk.getChunkZ()
                        + ",\"sections_mask\":" + chunk.getExtractedSize() + ",\"full\":" + chunk.func_149274_i();
            } else if (msg instanceof S26PacketMapChunkBulk) {
                fields += ",\"chunk_count\":" + ((S26PacketMapChunkBulk) msg).getChunkCount();
            } else if (msg instanceof S22PacketMultiBlockChange) {
                fields += ",\"block_count\":" + ((S22PacketMultiBlockChange) msg).getChangedBlocks().length;
            } else if (msg instanceof S23PacketBlockChange) {
                fields += UnifiedCapture.position(((S23PacketBlockChange) msg).getBlockPosition());
            } else if (msg instanceof C07PacketPlayerDigging) {
                C07PacketPlayerDigging dig = (C07PacketPlayerDigging) msg;
                fields += ",\"dig_action\":\"" + dig.getStatus() + "\"" + UnifiedCapture.position(dig.getPosition());
            } else if (msg instanceof C08PacketPlayerBlockPlacement) {
                C08PacketPlayerBlockPlacement use = (C08PacketPlayerBlockPlacement) msg;
                fields += UnifiedCapture.position(use.getPosition()) + ",\"face\":" + use.getPlacedBlockDirection();
            }
            events.add("packet_observed", fields);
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
