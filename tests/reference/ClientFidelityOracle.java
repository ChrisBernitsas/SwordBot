import com.mojang.authlib.GameProfile;
import java.lang.reflect.Field;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.UUID;
import net.minecraft.block.Block;
import net.minecraft.client.Minecraft;
import net.minecraft.client.entity.EntityOtherPlayerMP;
import net.minecraft.client.entity.EntityPlayerSP;
import net.minecraft.client.multiplayer.PlayerControllerMP;
import net.minecraft.client.multiplayer.WorldClient;
import net.minecraft.client.network.NetHandlerPlayClient;
import net.minecraft.entity.Entity;
import net.minecraft.entity.EntityTrackerEntry;
import net.minecraft.network.play.server.S14PacketEntity;
import net.minecraft.network.play.server.S18PacketEntityTeleport;
import net.minecraft.init.Bootstrap;
import net.minecraft.item.Item;
import net.minecraft.network.Packet;
import net.minecraft.profiler.Profiler;
import net.minecraft.scoreboard.Scoreboard;
import net.minecraft.stats.StatFileWriter;
import net.minecraft.util.BlockPos;
import net.minecraft.util.Vec3;
import net.minecraft.world.World;
import net.minecraft.world.WorldProviderSurface;
import net.minecraft.world.WorldSettings;
import net.minecraft.world.WorldType;
import net.minecraft.world.chunk.IChunkProvider;
import net.minecraft.world.storage.WorldInfo;
import sun.misc.Unsafe;

/** Headless calls into a locally installed MCP stable 22 Minecraft 1.8.9 build. */
public final class ClientFidelityOracle {
    private static GameProfile profile(int id) {
        return new GameProfile(new UUID(0, id), "fixture" + id);
    }

    private static final class FlatWorld extends World {
        FlatWorld() {
            super(null, new WorldInfo(new WorldSettings(0, WorldSettings.GameType.SURVIVAL, false, false,
                    WorldType.FLAT), "fixture"), new WorldProviderSurface(), new Profiler(), true);
        }

        protected IChunkProvider createChunkProvider() { return null; }
        protected int getRenderDistanceChunks() { return 8; }
        public BlockPos getSpawnPoint() { return new BlockPos(0, 4, 0); }
        public Scoreboard getScoreboard() { return new Scoreboard(); }
    }

    private static final class ClientConnection extends NetHandlerPlayClient {
        EntityPlayerSP attacker;
        final List<String> packets = new ArrayList<>();
        ClientConnection(Minecraft mc) { super(mc, null, null, profile(1)); }
        @Override public void addToSendQueue(Packet packet) {
            packets.add(packet.getClass().getSimpleName() + ":" + attacker.motionZ + ":" + attacker.isSprinting());
        }
    }

    private static final class OneEntityWorld extends WorldClient {
        Entity remote;
        OneEntityWorld() { super(null, null, 0, null, null); } // Allocated without world startup.
        @Override public Entity getEntityByID(int id) { return remote; }
    }

    private static final class Tracker extends EntityTrackerEntry {
        Tracker(Entity tracked) {
            super(tracked, 512, 2, false);
            updateCounter = 2;
        }
        @Override public void sendPacketToTrackedPlayers(Packet packet) {
            if (packet instanceof S14PacketEntity) {
                S14PacketEntity p = (S14PacketEntity) packet;
                System.out.println("pose " + p.func_149062_c() + " " + p.func_149061_d() + " "
                        + p.func_149064_e() + " " + p.func_149066_f() + " " + p.func_149063_g()
                        + " " + p.func_149060_h() + " " + p.getOnGround());
            } else if (packet instanceof S18PacketEntityTeleport) {
                S18PacketEntityTeleport p = (S18PacketEntityTeleport) packet;
                System.out.println("absolute " + p.getX() + " " + p.getY() + " " + p.getZ() + " "
                        + p.getYaw() + " " + p.getPitch() + " " + p.getOnGround());
            }
        }
    }

    public static void main(String[] args) throws Exception {
        field(Bootstrap.class, "alreadyRegistered").setBoolean(null, true);
        Block.registerBlocks();
        Item.registerItems();
        Unsafe unsafe = (Unsafe) field(Unsafe.class, "theUnsafe").get(null);
        Minecraft mc = (Minecraft) unsafe.allocateInstance(Minecraft.class);
        FlatWorld world = new FlatWorld();
        ClientConnection connection = new ClientConnection(mc);
        EntityPlayerSP client = new EntityPlayerSP(mc, world, connection, new StatFileWriter());
        mc.thePlayer = connection.attacker = client;
        client.rotationYaw = 90;
        client.rotationYawHead = 0;
        client.rotationPitch = 0;
        Vec3 look = client.getLook(1.0f);
        if (Math.abs(look.xCoord) > 0.001 || Math.abs(look.zCoord - 1.0) > 0.001) {
            throw new AssertionError("Mapped local player pick ray did not use head yaw: " + look);
        }
        client.rotationYaw = 0;
        PlayerControllerMP controller = new PlayerControllerMP(mc, connection);
        EntityOtherPlayerMP remote = new EntityOtherPlayerMP(world, profile(2));
        remote.setPosition(0, 4, 2);
        remote.onGround = client.onGround = true;
        client.inventory.currentItem = 1; // Force C09 through syncCurrentPlayItem.
        for (boolean sprint : new boolean[]{false, true}) {
            for (int resistance : new int[]{0, 19}) {
                client.setSprinting(sprint);
                client.motionX = .2;
                client.motionY = .03;
                client.motionZ = .4;
                remote.setHealth(20);
                remote.hurtResistantTime = resistance;
                remote.motionX = remote.motionY = remote.motionZ = 0;
                connection.packets.clear();
                client.swingItem();
                controller.attackEntity(client, remote);
                System.out.println("attack " + sprint + " " + resistance + " " + client.motionX + " "
                        + client.motionY + " " + client.motionZ + " " + client.sprintingTicksLeft
                        + " " + remote.getHealth() + " " + remote.motionY + " " + remote.motionZ);
                if (resistance == 0) System.out.println("wire " + String.join(" ", connection.packets));
            }
        }
        remote.setPosition(0, 4, 0);
        remote.rotationYaw = 168.75f;
        remote.rotationPitch = 0;
        remote.setPositionAndRotation2(3, 5, -3, -168.75f, 45, 3, false);
        for (int i = 0; i < 3; i++) {
            remote.onLivingUpdate();
            System.out.println("interpolate " + remote.posX + " " + remote.posY + " " + remote.posZ
                    + " " + remote.rotationYaw + " " + remote.rotationPitch);
        }
        OneEntityWorld receiver = (OneEntityWorld) unsafe.allocateInstance(OneEntityWorld.class);
        receiver.remote = remote;
        field(Minecraft.class, "mcThread").set(mc, Thread.currentThread());
        field(NetHandlerPlayClient.class, "clientWorldController").set(connection, receiver);
        remote.setPosition(0, 4, 0);
        remote.rotationYaw = remote.rotationPitch = 0;
        connection.handleEntityMovement(new S14PacketEntity.S17PacketEntityLookMove(
                2, (byte) 0, (byte) 0, (byte) 0, (byte) 64, (byte) 32, true));
        remote.onLivingUpdate();
        connection.handleEntityMovement(new S14PacketEntity.S15PacketEntityRelMove(
                2, (byte) 12, (byte) 0, (byte) 0, true));
        for (int i = 0; i < 3; i++) remote.onLivingUpdate();
        System.out.println("position-only " + remote.posX + " " + remote.rotationYaw + " " + remote.rotationPitch);
        remote.setPosition(0, 4, 0);
        remote.rotationYaw = remote.rotationPitch = 0;
        remote.onGround = true;
        remote.isAirBorne = false;
        Tracker tracker = new Tracker(remote);
        remote.setPosition(-.07, 4, 0); // Quantized -3 is below the threshold.
        tracker.updatePlayerList(Collections.emptyList());
        remote.setPosition(-.126, 4, 0); // Quantized -5, unscheduled without dirty state.
        tracker.updatePlayerList(Collections.emptyList());
        remote.rotationYaw = 90;
        tracker.updatePlayerList(Collections.emptyList());
        remote.onGround = false;
        remote.isAirBorne = true;
        remote.setPosition(-.126, 4.42, 0);
        tracker.updatePlayerList(Collections.emptyList());

        remote.setPosition(0, 4.09375, 0);
        remote.onGround = false;
        Tracker landing = new Tracker(remote);
        remote.setPosition(0, 4, 0);
        remote.onGround = true;
        landing.updatePlayerList(Collections.emptyList());
        while (landing.updateCounter <= 60) landing.updatePlayerList(Collections.emptyList());
    }

    private static Field field(Class<?> owner, String name) throws Exception {
        Field f = owner.getDeclaredField(name);
        f.setAccessible(true);
        return f;
    }
}
