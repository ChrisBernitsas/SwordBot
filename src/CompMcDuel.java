package com.example;

import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Properties;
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

/** Opt-in private duel session. No round markers, matchmaking or packet injection. */
final class CompMcDuel {
    static final String RESOURCE = "/assets/swordbot/compmc-private-duel";
    private static final Logger LOG = LogManager.getLogger("SwordBot");
    private static final String[] MODELS = {"V2A", "V2B", "A223", "B223"};
    private static final String[] MODEL_LABELS = {"V2A (39M)", "V2B (40M)", "A223", "B223"};
    private static final int[] CAPS = {4, 6, 8, 10, 12, 15, 20, 30};
    private final Minecraft mc;
    private final Consumer<String> say;
    private final CompMcMatch match = new CompMcMatch();
    private NetworkManager observedConnection;
    private Channel observedSocket;
    private ChatObserver chatObserver;
    private EntityPlayerSP observedPlayer;
    private double observedX, observedY, observedZ;
    private long armedGeneration;
    private int model = MODELS.length - 1, cap = CAPS.length - 1;
    private boolean sampled;
    private String name = CompMcScope.TARGET;
    private EntityPlayer target;
    private EntityPlayerSP own;
    private WorldClient world;
    private NetworkManager connection;
    private Channel socket;
    private V2LiveInput feedback;
    private V2Policy policy;
    private long lastDisarm;
    private double ownX, ownY, ownZ, targetX, targetY, targetZ;

    CompMcDuel(Minecraft mc, Consumer<String> say) {
        this.mc = mc;
        this.say = say;
    }

    boolean active() { return policy != null; }

    boolean onServer() {
        return mc.getCurrentServerData() != null && CompMcScope.server(mc.getCurrentServerData().serverIP);
    }

    void observeConnection() {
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

    void configure(int key) {
        if (!onServer()) return;
        if (active()) {
            say.accept("Press F8 to disarm before changing settings.");
            return;
        }
        if (key == 0) cap = (cap + 1) % CAPS.length;
        if (key == 1) model = (model + 1) % MODELS.length;
        if (key == 2) sampled = !sampled;
        say.accept(settings());
    }

    private String settings() {
        return MODEL_LABELS[model] + (sampled ? " sampled" : " greedy") + " | " + CAPS[cap] + " CPS | " + name;
    }

    void arm() {
        try {
            if (!onServer()) throw new IllegalStateException("Connect to " + CompMcScope.HOST + " first.");
            if (mc.theWorld == null || mc.thePlayer == null || mc.playerController == null)
                throw new IllegalStateException("The local player or world is still loading.");
            if (mc.getNetHandler() == null) throw new IllegalStateException("The game connection is still loading.");
            if (observedSocket == null) throw new IllegalStateException("Private duel verification is unavailable on this connection.");
            if (!match.active(mc.theWorld))
                throw new IllegalStateException("Wait for a confirmed private duel with " + CompMcScope.TARGET + ".");
            String focus = focusProblem();
            if (focus != null) throw new IllegalStateException(focus);
            if (lastDisarm != 0 && System.nanoTime() - lastDisarm < RollingClicks.SECOND)
                throw new IllegalStateException("Wait one second after disarming before starting again.");
            Path configuration = mc.mcDataDir.toPath().resolve("swordbot-private-duel.properties");
            Properties properties = new Properties();
            if (Files.isRegularFile(configuration)) {
                try (InputStream stream = Files.newInputStream(configuration)) { properties.load(stream); }
            }
            name = properties.getProperty("opponent", CompMcScope.TARGET).trim();
            if (!CompMcScope.TARGET.equalsIgnoreCase(name))
                throw new IllegalArgumentException("Current permission is scoped to " + CompMcScope.TARGET);
            own = mc.thePlayer;
            world = mc.theWorld;
            target = CompMcScope.findOpponent(world.playerEntities, own, EntityPlayer::getName);
            if (!CompMcScope.withinArmRange(own.getDistanceSqToEntity(target)))
                throw new IllegalStateException(name + " must be within " + CompMcScope.ARM_RANGE + " blocks to arm.");
            String problem = participantProblem();
            if (problem != null) throw new IllegalStateException(problem);
            connection = mc.getNetHandler().getNetworkManager();
            socket = Recorder.findChannel(connection);
            if (!socket.isActive()) throw new IllegalStateException("No active duel connection.");
            V2Policy selected = V2Policy.load(CompMcDuel.class.getResourceAsStream(
                    "/assets/swordbot/policies/" + MODELS[model] + ".bin"), CAPS[cap]);
            feedback = new V2LiveInput(mc, socket, target);
            if (!feedback.hasCounters())
                throw new IllegalStateException("Unavailable V2 client counters: " + feedback.missingCounters() + ".");
            rememberPosition();
            armedGeneration = match.generation();
            chatObserver.attackTarget = target.getEntityId();
            policy = selected;
            say.accept("Private duel armed | " + settings() + " | F8 disarms");
        } catch (Exception error) {
            close();
            String detail = error.getMessage();
            if (detail == null || detail.isEmpty()) detail = error.getClass().getSimpleName();
            LOG.warn("Private duel could not arm: {}", detail);
            say.accept("Could not arm: " + detail);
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
        if (!target.isEntityAlive()) return name + " is dead.";
        if (target.isInvisible()) return name + " is currently invisible.";
        if (target.isSpectator()) return name + " is a spectator.";
        NetworkPlayerInfo info = mc.getNetHandler().getPlayerInfo(target.getUniqueID());
        GameType mode = info == null ? null : info.getGameType();
        if (mode != null && mode != GameType.NOT_SET && !combatMode(mode))
            return name + "'s advertised game mode is " + mode + ".";
        return null;
    }

    private void rememberPosition() {
        ownX = own.posX; ownY = own.posY; ownZ = own.posZ;
        targetX = target.posX; targetY = target.posY; targetZ = target.posZ;
    }

    String endReason() {
        if (!onServer() || mc.getNetHandler() == null || connection != mc.getNetHandler().getNetworkManager()
                || !socket.isActive() || mc.theWorld != world || mc.thePlayer != own) return "connection or world changed";
        if (!match.active(world)) return "the private duel is no longer confirmed";
        if (armedGeneration != match.generation()) return "a duel participant died";
        if (mc.playerController == null) return "player controller changed";
        try {
            if (CompMcScope.findOpponent(world.playerEntities, own, EntityPlayer::getName) != target)
                return name + "'s entity changed";
        } catch (IllegalStateException error) {
            return error.getMessage();
        }
        String problem = participantProblem();
        if (problem != null) return problem;
        if (mc.currentScreen != null || !mc.inGameHasFocus) return "menu opened or window lost focus";
        if (own.getDistanceSq(ownX, ownY, ownZ) > 64 || target.getDistanceSq(targetX, targetY, targetZ) > 64)
            return "player position jumped";
        rememberPosition();
        return null;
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
        bot.playV2(own, target, null, policy, feedback, sampled, this);
    }

    void close() {
        if (active()) lastDisarm = System.nanoTime();
        if (chatObserver != null) chatObserver.attackTarget = null;
        policy = null;
        if (feedback != null) feedback.close();
        feedback = null;
        target = null;
        own = null;
        world = null;
        connection = null;
        socket = null;
    }
}
