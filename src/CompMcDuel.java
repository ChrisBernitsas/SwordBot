package com.example;

import java.util.function.Consumer;

import io.netty.channel.Channel;
import io.netty.channel.ChannelDuplexHandler;
import io.netty.channel.ChannelHandlerContext;
import io.netty.channel.ChannelPromise;
import net.minecraft.client.Minecraft;
import net.minecraft.client.entity.EntityPlayerSP;
import net.minecraft.client.multiplayer.WorldClient;
import net.minecraft.client.network.NetworkPlayerInfo;
import net.minecraft.entity.player.EntityPlayer;
import net.minecraft.item.ItemSword;
import net.minecraft.network.NetworkManager;
import net.minecraft.network.play.client.C01PacketChatMessage;
import net.minecraft.network.play.client.C02PacketUseEntity;
import net.minecraft.network.play.server.S02PacketChat;
import net.minecraft.network.play.server.S45PacketTitle;
import net.minecraft.util.MovingObjectPosition;
import net.minecraft.world.WorldSettings.GameType;

import org.apache.logging.log4j.LogManager;
import org.apache.logging.log4j.Logger;

/** Opt-in private duel session with passive round annotations from client observations. */
final class CompMcDuel {
    static final String RESOURCE = "/assets/swordbot/compmc-private-duel";
    private static final Logger LOG = LogManager.getLogger("SwordBot");
    private final Minecraft mc;
    private final Consumer<String> say;
    private final SwordBotSettings settings;
    private String status = "";
    private final CompMcMatch match = new CompMcMatch();
    private NetworkManager observedConnection;
    private Channel observedSocket;
    private ChatObserver chatObserver;
    private EntityPlayerSP observedPlayer;
    private double observedX, observedY, observedZ;
    private long boundGeneration;
    private EntityPlayer target;
    private EntityPlayerSP own;
    private WorldClient world;
    private NetworkManager connection;
    private Channel socket;
    private V2LiveInput feedback;
    private V2Policy policy;
    private long lastDisarm;
    private double ownX, ownY, ownZ, targetX, targetY, targetZ;

    CompMcDuel(Minecraft mc, Consumer<String> say, SwordBotSettings settings) {
        this.mc = mc;
        this.say = say;
        this.settings = settings;
    }

    boolean active() { return policy != null; }

    boolean onServer() {
        return mc.getCurrentServerData() != null && CompMcScope.server(mc.getCurrentServerData().serverIP);
    }

    void recordMatch(Recorder recorder) {
        if (recorder == null) return;
        boolean verified = match.active(mc.theWorld);
        com.google.gson.JsonObject state = new com.google.gson.JsonObject();
        state.addProperty("source", "client_inferred");
        state.addProperty("duel_generation", match.generation());
        state.addProperty("model", settings.model);
        state.addProperty("checkpoint_sha256", CompMcModels.checkpointHash(settings.model));
        state.addProperty("sampled", settings.sampled);
        state.addProperty("cps", settings.cps);
        EntityPlayer opponent = verified ? mc.theWorld.getPlayerEntityByName(settings.selectedTarget()) : null;
        if (opponent != null) state.addProperty("target_id", opponent.getEntityId());
        recorder.privateMatch(verified ? mc.theWorld : null, match.generation(),
                verified && match.recentDeath(System.nanoTime()), state, match.outcome());
    }

    String modelName() { return settings.model; }

    void observeConnection() {
        match.select(settings.selectedTarget());
        NetworkManager current = onServer() && mc.getNetHandler() != null
                ? mc.getNetHandler().getNetworkManager() : null;
        if (current != observedConnection || observedSocket != null && !observedSocket.isActive()) {
            if (observedSocket != null && observedSocket.pipeline().context(chatObserver) != null)
                observedSocket.pipeline().remove(chatObserver);
            observedConnection = current;
            observedSocket = null;
            chatObserver = null;
            match.clear();
        }
        match.worldChanged(mc.theWorld);
        EntityPlayerSP player = mc.thePlayer;
        if (player != null && match.active(mc.theWorld)) {
            if (player == observedPlayer && player.getDistanceSq(observedX, observedY, observedZ) > 64
                    && !match.recentDeath(System.nanoTime())) match.clear();
            observedPlayer = player;
            observedX = player.posX; observedY = player.posY; observedZ = player.posZ;
        } else {
            observedPlayer = null;
        }
        if (current == null || observedSocket != null) return;
        try {
            Channel candidate = Recorder.findChannel(current);
            if (!candidate.isActive() || candidate.pipeline().get("packet_handler") == null) return;
            ChatObserver observer = new ChatObserver();
            candidate.pipeline().addBefore("packet_handler", "swordbot_compmc_match", observer);
            observedSocket = candidate;
            chatObserver = observer;
        } catch (IllegalAccessException ignored) {
            // Fail closed. F8 explains that verification is unavailable.
        }
    }

    private final class ChatObserver extends ChannelDuplexHandler {
        private volatile Integer attackTarget;
        @Override public void channelRead(ChannelHandlerContext ctx, Object message) throws Exception {
            super.channelRead(ctx, message);
            if (message instanceof S02PacketChat) {
                S02PacketChat chat = (S02PacketChat) message;
                if (chat.getType() == 2 || chat.getChatComponent() == null) return;
                String text = chat.getChatComponent().getUnformattedText();
                long now = System.nanoTime();
                mc.addScheduledTask(() -> {
                    if (chatObserver == this && onServer()) {
                        EntityPlayerSP player = mc.thePlayer;
                        match.select(settings.selectedTarget());
                        match.receive(text, now, mc.theWorld, player == null ? null : player.getName());
                    }
                });
            } else if (message instanceof S45PacketTitle) {
                S45PacketTitle title = (S45PacketTitle) message;
                if (title.getMessage() == null) return;
                String text = title.getMessage().getUnformattedText();
                mc.addScheduledTask(() -> {
                    if (chatObserver == this && onServer()) match.receiveTitle(text);
                });
            }
        }

        @Override public void write(ChannelHandlerContext ctx, Object message, ChannelPromise promise) throws Exception {
            Integer expectedId = attackTarget;
            if (expectedId != null && message instanceof C02PacketUseEntity
                    && ((C02PacketUseEntity) message).getAction() == C02PacketUseEntity.Action.ATTACK
                    && Recorder.packetEntityId((C02PacketUseEntity) message) != expectedId) {
                // A later client pick must not turn an ordinary key tap into an attack on a bystander.
                promise.trySuccess();
                return;
            }
            if (message instanceof C01PacketChatMessage) {
                String text = ((C01PacketChatMessage) message).getMessage();
                mc.addScheduledTask(() -> {
                    if (chatObserver == this) match.sentChat(text);
                });
            }
            super.write(ctx, message, promise);
        }
    }

    void arm() {
        try {
            if (!onServer()) throw new IllegalStateException("Connect to " + CompMcScope.HOST + " first.");
            if (mc.theWorld == null || mc.thePlayer == null || mc.playerController == null
                    || mc.getNetHandler() == null || observedSocket == null || !observedSocket.isActive())
                throw new IllegalStateException("The world or private duel verification is still loading.");
            if (lastDisarm != 0 && System.nanoTime() - lastDisarm < RollingClicks.SECOND)
                throw new IllegalStateException("Wait one second after disarming before starting again.");
            world = mc.theWorld;
            connection = mc.getNetHandler().getNetworkManager();
            socket = observedSocket;
            policy = V2Policy.load(CompMcDuel.class.getResourceAsStream(
                    "/assets/swordbot/policies/" + settings.model + ".bin"), settings.cps);
            say.accept("Private duel enabled | " + settings.description() + " | " + settings.selectedTarget());
        } catch (Exception error) {
            close();
            LOG.warn("Private duel could not enable", error);
            say.accept("Could not enable: " + error.getMessage());
        }
    }

    private String focusProblem() {
        if (mc.currentScreen != null) return "Close " + mc.currentScreen.getClass().getSimpleName() + " before arming.";
        if (!mc.inGameHasFocus) return "Click into the game window so Minecraft captures the mouse.";
        return null;
    }

    private static boolean combatMode(GameType mode) {
        return mode == GameType.SURVIVAL || mode == GameType.ADVENTURE;
    }

    private String participantProblem() {
        if (!own.isEntityAlive()) return "Your player is dead.";
        GameType ownMode = mc.playerController.getCurrentGameType();
        if (own.isSpectator() || !combatMode(ownMode)) return "Your game mode is " + ownMode + "; use Survival or Adventure.";
        if (!target.isEntityAlive()) return settings.selectedTarget() + " is dead.";
        if (target.isInvisible()) return settings.selectedTarget() + " is currently invisible.";
        if (target.isSpectator()) return settings.selectedTarget() + " is a spectator.";
        NetworkPlayerInfo info = mc.getNetHandler().getPlayerInfo(target.getUniqueID());
        GameType mode = info == null ? null : info.getGameType();
        if (mode != null && mode != GameType.NOT_SET && !combatMode(mode))
            return settings.selectedTarget() + "'s advertised game mode is " + mode + ".";
        return null;
    }

    private void rememberPosition() {
        ownX = own.posX; ownY = own.posY; ownZ = own.posZ;
        targetX = target.posX; targetY = target.posY; targetZ = target.posZ;
    }

    String endReason() {
        if (!onServer() || mc.getNetHandler() == null || connection != mc.getNetHandler().getNetworkManager()
                || !socket.isActive() || mc.theWorld != world) return "connection or world changed";
        return null;
    }

    private String prepareRound() {
        if (!match.active(world)) return "Waiting for confirmed private duel with " + settings.selectedTarget();
        if (match.recentDeath(System.nanoTime())) return "Waiting for the next round";
        String focus = focusProblem();
        if (focus != null) return focus;
        if (mc.playerController == null || mc.thePlayer == null) return "Waiting for the local player";
        EntityPlayer opponent;
        try {
            opponent = CompMcScope.findOpponent(world.playerEntities, mc.thePlayer, EntityPlayer::getName, settings.selectedTarget());
        } catch (IllegalStateException error) {
            return error.getMessage();
        }
        if (!CompMcScope.withinArmRange(mc.thePlayer.getDistanceSqToEntity(opponent)))
            return "Waiting for " + settings.selectedTarget() + " within 100 blocks";
        if (feedback != null && (own != mc.thePlayer || target != opponent || boundGeneration != match.generation()
                || own.getDistanceSq(ownX, ownY, ownZ) > 64 || target.getDistanceSq(targetX, targetY, targetZ) > 64)) {
            return "Waiting for the new round position";
        }
        own = mc.thePlayer;
        target = opponent;
        String problem = participantProblem();
        if (problem != null) return problem;
        if (feedback == null) {
            feedback = new V2LiveInput(mc, socket, target);
            if (!feedback.hasCounters())
                throw new IllegalStateException("Unavailable V2 client counters: " + feedback.missingCounters());
            policy.resetHistory();
            boundGeneration = match.generation();
            chatObserver.attackTarget = target.getEntityId();
        }
        rememberPosition();
        return "";
    }

    boolean canAttack() {
        MovingObjectPosition pick = mc.objectMouseOver;
        return pick != null && CompMcScope.mayAttack(
                pick.typeOfHit == MovingObjectPosition.MovingObjectType.ENTITY, pick.entityHit, target);
    }

    boolean canUse() {
        MovingObjectPosition pick = mc.objectMouseOver;
        return own.getHeldItem() != null && own.getHeldItem().getItem() instanceof ItemSword
                && (pick == null || pick.typeOfHit == MovingObjectPosition.MovingObjectType.MISS || pick.entityHit == target);
    }

    void tick(SwordBot bot) {
        String wait = prepareRound();
        if (!wait.equals(status)) {
            say.accept(wait.isEmpty() ? "Fighting " + settings.selectedTarget() : wait);
            status = wait;
        }
        if (!wait.isEmpty()) {
            if (feedback != null) bot.releaseAll();
            suspend();
            return;
        }
        bot.playV2(own, target, Recorder.instance(), policy, feedback, settings.sampled, this);
    }

    private void suspend() {
        if (chatObserver != null) chatObserver.attackTarget = null;
        if (feedback != null) feedback.close();
        feedback = null;
        target = null;
        own = null;
    }

    void close() {
        if (active()) lastDisarm = System.nanoTime();
        suspend();
        policy = null;
        status = "";
        world = null;
        connection = null;
        socket = null;
    }
}
