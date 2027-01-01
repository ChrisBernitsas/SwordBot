package com.example;

import java.nio.charset.StandardCharsets;
import java.util.Queue;
import java.util.concurrent.ConcurrentLinkedQueue;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import io.netty.channel.Channel;
import io.netty.channel.ChannelHandlerContext;
import io.netty.channel.ChannelInboundHandlerAdapter;
import net.minecraft.client.Minecraft;
import net.minecraft.network.NetworkManager;
import net.minecraft.network.PacketBuffer;
import net.minecraft.network.play.server.S3FPacketCustomPayload;

/** Receives opt-in round markers on the verified lab connection. No packets or inputs are emitted. */
final class RoundClient {
    private static final String HANDLER = "swordbot_round_markers";
    private static final String CHANNEL = "SwordBotRound";
    private NetworkManager network;
    private Channel socket;
    private Markers markers;
    private JsonObject last, combatStats;
    private boolean managed;
    private boolean bot;
    private boolean fighting;
    private String opponent = "fixed";
    private int roundId;
    private int botCps = 30;
    private int targetId = -1;
    private int retryTicks;

    static boolean isV2(String name) {
        return name != null && name.matches("v2[ab]|[ab]223|overnight-[ab]|terrain-[ab]-(mid|final)");
    }

    boolean managesBot() { return managed && bot; }
    boolean onLoopback() { return socket != null && Recorder.isManagedRoundSocket(socket); }
    Channel verifiedSocket() { return onLoopback() ? socket : null; }
    boolean fighting() { return fighting; }
    String opponent() { return opponent; }
    int roundId() { return roundId; }
    int botCps() { return botCps; }
    JsonObject combatStats() { return combatStats; }
    int targetId() { return targetId; }

    void tick(Minecraft mc, Recorder recorder) {
        NetworkManager current = mc.getNetHandler() == null ? null : mc.getNetHandler().getNetworkManager();
        if (current != network || (socket != null && !socket.isOpen())) {
            if (socket != null && socket.pipeline().get(HANDLER) != null) socket.pipeline().remove(HANDLER);
            network = current;
            socket = null;
            markers = null;
            managed = bot = fighting = false;
            last = combatStats = null;
            retryTicks = 0;
        }
        if (network == null) return;
        if (socket == null) {
            try {
                Channel candidate = Recorder.findChannel(network);
                if (candidate.remoteAddress() == null) return;
                socket = candidate;
            } catch (IllegalAccessException ignored) {
                return;
            }
        }
        if (!Recorder.isManagedRoundSocket(socket)) return;
        if (markers == null && socket.pipeline().get("packet_handler") != null) {
            markers = new Markers();
            socket.pipeline().addBefore("packet_handler", HANDLER, markers);
        }
        if (markers == null) return;

        String raw;
        while ((raw = markers.queue.poll()) != null) {
            try {
                JsonObject event = new JsonParser().parse(raw).getAsJsonObject();
                consume(event, recorder);
            } catch (RuntimeException error) {
                System.err.println("SwordBot ignored an invalid local round marker: " + error.getMessage());
            }
        }
        if (managed && !recorder.recording() && mc.thePlayer != null && mc.theWorld != null && retryTicks-- <= 0) {
            retryTicks = 20;
            recorder.start();
            if (recorder.recording()) recorder.roundMarker("round_resume", last);
        }
    }

    private void consume(JsonObject event, Recorder recorder) {
        String kind = event.get("event").getAsString();
        if ("round_stats".equals(kind)) {
            if (fighting && bot && last != null && event.get("round_id").getAsInt() == roundId
                    && event.get("session_id").equals(last.get("session_id"))) {
                combatStats = event.getAsJsonObject("combat");
            }
            return;
        }
        if ("round_stop".equals(kind)) {
            if (managed && recorder.recording()) {
                recorder.roundInputMarker(kind, event);
                recorder.roundMarker(kind, event);
                recorder.stop("round_session_stop", "Round recordings saved");
            }
            managed = bot = fighting = false;
            last = null;
            return;
        }
        if (!"round_ready".equals(kind) && !"round_start".equals(kind) && !"round_end".equals(kind)) return;
        int cps = event.has("bot_cps") ? event.get("bot_cps").getAsInt() : 30;
        if (cps < 1 || cps > 30) throw new IllegalArgumentException("Invalid round CPS limit");
        botCps = cps;
        bot = event.get("bot").getAsBoolean();
        opponent = event.get("opponent").getAsString();
        roundId = event.get("round_id").getAsInt();
        targetId = event.has("human_entity") ? event.get("human_entity").getAsInt() : -1;
        fighting = "round_start".equals(kind);
        if (fighting) combatStats = null;
        else if (bot && "round_end".equals(kind) && event.has("combat")) {
            combatStats = event.getAsJsonObject("combat").getAsJsonObject("bot");
        }
        managed = true;
        last = event;
        if (!recorder.recording()) {
            recorder.start();
            retryTicks = 20;
        }
        if (recorder.recording()) {
            recorder.roundInputMarker(kind, event);
            recorder.roundMarker(kind, event);
        }
    }

    private static final class Markers extends ChannelInboundHandlerAdapter {
        final Queue<String> queue = new ConcurrentLinkedQueue<>();

        @Override public void channelRead(ChannelHandlerContext ctx, Object message) throws Exception {
            if (message instanceof S3FPacketCustomPayload) {
                S3FPacketCustomPayload packet = (S3FPacketCustomPayload) message;
                if (CHANNEL.equals(packet.getChannelName())) {
                    PacketBuffer payload = packet.getBufferData();
                    int size = payload.readableBytes();
                    if (size > 0 && size <= 8192) {
                        queue.add(payload.toString(payload.readerIndex(), size, StandardCharsets.UTF_8));
                    }
                }
            }
            super.channelRead(ctx, message);
        }
    }
}
