package com.example;

import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Properties;
import java.util.function.Consumer;

import io.netty.channel.Channel;
import net.minecraft.client.Minecraft;
import net.minecraft.client.entity.EntityPlayerSP;
import net.minecraft.client.multiplayer.WorldClient;
import net.minecraft.client.network.NetworkPlayerInfo;
import net.minecraft.entity.player.EntityPlayer;
import net.minecraft.item.ItemSword;
import net.minecraft.network.NetworkManager;
import net.minecraft.util.MovingObjectPosition;

/** Opt-in private duel session. No round markers, matchmaking or packet injection. */
final class CompMcDuel {
    static final String RESOURCE = "/assets/swordbot/compmc-private-duel";
    private static final String[] MODELS = {"A162", "B162", "A223", "B223"};
    private static final int[] CAPS = {4, 6, 8, 10, 12, 15, 20, 30};
    private final Minecraft mc;
    private final Consumer<String> say;
    private int model = MODELS.length - 1, cap = CAPS.length - 1;
    private boolean sampled = true;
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
        return MODELS[model] + (sampled ? " sampled" : " greedy") + " | " + CAPS[cap] + " CPS | " + name;
    }

    void arm() {
        if (!onServer() || mc.currentScreen != null || mc.theWorld == null
                || mc.thePlayer == null || mc.getNetHandler() == null || !mc.inGameHasFocus) return;
        if (lastDisarm != 0 && System.nanoTime() - lastDisarm < RollingClicks.SECOND) {
            say.accept("Wait one second after disarming before starting again.");
            return;
        }
        try {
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
            target = soleOpponent();
            if (!alive(own) || !alive(target) || !survival(own) || !survival(target))
                throw new IllegalStateException("Enter the private Survival duel alone with " + name + " before arming.");
            connection = mc.getNetHandler().getNetworkManager();
            socket = Recorder.findChannel(connection);
            if (!socket.isActive()) throw new IllegalStateException("No active duel connection.");
            V2Policy selected = V2Policy.load(CompMcDuel.class.getResourceAsStream(
                    "/assets/swordbot/policies/" + MODELS[model] + ".bin"), CAPS[cap]);
            feedback = new V2LiveInput(mc, socket, target);
            if (!feedback.hasCounters()) throw new IllegalStateException("V2 cooldown counters are unavailable.");
            rememberPosition();
            policy = selected;
            say.accept("Private duel armed | " + settings() + " | F8 disarms");
        } catch (Exception error) {
            close();
            say.accept("Could not arm: " + error.getMessage());
        }
    }

    private EntityPlayer soleOpponent() {
        EntityPlayer found = null;
        for (EntityPlayer player : world.playerEntities) {
            if (player == own) continue;
            if (found != null || !name.equalsIgnoreCase(player.getName())) return null;
            found = player;
        }
        return found;
    }

    private static boolean alive(EntityPlayer player) {
        return player != null && !player.isInvisible() && player.isEntityAlive() && !player.isSpectator();
    }

    private boolean survival(EntityPlayer player) {
        NetworkPlayerInfo info = mc.getNetHandler().getPlayerInfo(player.getUniqueID());
        return info != null && "survival".equals(info.getGameType().getName());
    }

    private void rememberPosition() {
        ownX = own.posX; ownY = own.posY; ownZ = own.posZ;
        targetX = target.posX; targetY = target.posY; targetZ = target.posZ;
    }

    String endReason() {
        if (!onServer() || mc.getNetHandler() == null || connection != mc.getNetHandler().getNetworkManager()
                || !socket.isActive() || mc.theWorld != world || mc.thePlayer != own) return "connection or world changed";
        if (!alive(own) || !alive(target) || soleOpponent() != target || !survival(own) || !survival(target))
            return "duel participants changed or died";
        if (mc.currentScreen != null || !mc.inGameHasFocus) return "menu opened or window lost focus";
        if (own.getDistanceSq(ownX, ownY, ownZ) > 64 || target.getDistanceSq(targetX, targetY, targetZ) > 64)
            return "player position jumped";
        rememberPosition();
        return null;
    }

    boolean canAttack() {
        MovingObjectPosition pick = mc.objectMouseOver;
        return pick != null && (pick.entityHit == target || pick.typeOfHit == MovingObjectPosition.MovingObjectType.MISS);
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
