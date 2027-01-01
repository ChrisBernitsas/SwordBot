import com.mojang.authlib.GameProfile;
import com.google.common.base.Predicate;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.UUID;
import net.minecraft.block.Block;
import net.minecraft.block.state.IBlockState;
import net.minecraft.init.Blocks;
import net.minecraft.client.Minecraft;
import net.minecraft.client.entity.EntityOtherPlayerMP;
import net.minecraft.client.entity.EntityPlayerSP;
import net.minecraft.client.multiplayer.PlayerControllerMP;
import net.minecraft.client.multiplayer.WorldClient;
import net.minecraft.client.network.NetHandlerPlayClient;
import net.minecraft.client.renderer.EntityRenderer;
import net.minecraft.client.settings.GameSettings;
import net.minecraft.client.settings.KeyBinding;
import net.minecraft.entity.Entity;
import net.minecraft.entity.EntityTrackerEntry;
import net.minecraft.entity.EnumCreatureAttribute;
import net.minecraft.entity.player.EntityPlayer;
import net.minecraft.enchantment.Enchantment;
import net.minecraft.enchantment.EnchantmentHelper;
import net.minecraft.network.play.server.S14PacketEntity;
import net.minecraft.network.play.server.S18PacketEntityTeleport;
import net.minecraft.network.play.server.S2FPacketSetSlot;
import net.minecraft.init.Bootstrap;
import net.minecraft.init.Items;
import net.minecraft.item.Item;
import net.minecraft.item.ItemArmor.ArmorMaterial;
import net.minecraft.item.ItemStack;
import net.minecraft.network.Packet;
import net.minecraft.profiler.Profiler;
import net.minecraft.scoreboard.Scoreboard;
import net.minecraft.stats.StatFileWriter;
import net.minecraft.util.AxisAlignedBB;
import net.minecraft.util.BlockPos;
import net.minecraft.util.DamageSource;
import net.minecraft.util.MovingObjectPosition;
import net.minecraft.util.MovementInputFromOptions;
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

    private static class FlatWorld extends World {
        FlatWorld() {
            super(null, new WorldInfo(new WorldSettings(0, WorldSettings.GameType.SURVIVAL, false, false,
                    WorldType.FLAT), "fixture"), new WorldProviderSurface(), new Profiler(), true);
        }

        protected IChunkProvider createChunkProvider() { return null; }
        protected int getRenderDistanceChunks() { return 8; }
        public BlockPos getSpawnPoint() { return new BlockPos(0, 4, 0); }
        public Scoreboard getScoreboard() { return new Scoreboard(); }
        @Override public MovingObjectPosition rayTraceBlocks(Vec3 from, Vec3 to,
                boolean liquid, boolean ignoreNoBox, boolean lastMiss) {
            return lastMiss ? new MovingObjectPosition(MovingObjectPosition.MovingObjectType.MISS,
                    to, null, new BlockPos(to)) : null;
        }
    }

    private static final class BridgeWorld extends FlatWorld {
        private final AxisAlignedBB[] solids = {
            new AxisAlignedBB(-2,3,-5,3,4,0), new AxisAlignedBB(0,3,0,1,4,8),
            new AxisAlignedBB(-2,3,8,3,4,13), new AxisAlignedBB(0,4,9,1,7,10)
        };

        @Override public List<AxisAlignedBB> getCollidingBoundingBoxes(Entity entity, AxisAlignedBB query) {
            List<AxisAlignedBB> result = new ArrayList<>();
            for (AxisAlignedBB solid : solids) if (query.intersectsWith(solid)) result.add(solid);
            return result;
        }

        @Override public IBlockState getBlockState(BlockPos pos) {
            AxisAlignedBB block = new AxisAlignedBB(pos, pos.add(1,1,1));
            for (AxisAlignedBB solid : solids) {
                if (block.intersectsWith(solid)) return Blocks.stone.getDefaultState();
            }
            return Blocks.air.getDefaultState();
        }

        @Override public boolean isAreaLoaded(BlockPos from, BlockPos to) { return false; }
        @Override public boolean isFlammableWithin(AxisAlignedBB bounds) { return false; }
        @Override public boolean handleMaterialAcceleration(AxisAlignedBB box,
                net.minecraft.block.material.Material material, Entity entity) { return false; }
    }

    private static void checkTerrain(Minecraft mc) {
        BridgeWorld world = new BridgeWorld();
        EntityPlayerSP player = new EntityPlayerSP(mc, world, new ClientConnection(mc), new StatFileWriter()) {
            @Override public void playSound(String name, float volume, float pitch) { }
        };
        player.movementInput = new net.minecraft.util.MovementInput();
        double[][] cases = {
            {.9,4,4.5, .8,-.0784,0, 1,1}, {.9,4,4.5, .8,-.0784,0, 1,0},
            {.9,4,4.5, .8,-.0784,0, 0,1}, {.9,4,4.5, .8,.42,0, 1,1},
            {.9,4,4.5, .8,.42,0, 1,0}, {.9,4,4.5, .8,.42,0, 0,1},
            {.8,4,-.1, .7,-.0784,.8, 1,1}, {.5,4,7.75, 0,-.0784,.4, 1,0},
            {.5,4,8.5, 0,-.0784,.6, 1,0}, {.5,8,-2.5, 0,-5,0, 0,0},
        };
        for (double[] c : cases) {
            player.setPosition(c[0],c[1],c[2]);
            player.onGround = c[6] != 0;
            player.fallDistance = 0;
            player.movementInput.sneak = c[7] != 0;
            player.moveEntity(c[3],c[4],c[5]);
            System.out.printf(java.util.Locale.ROOT, "terrain %.17g %.17g %.17g %.17g %.17g %.17g %b %b %.17g %.17g %.17g %b\n",
                    c[0],c[1],c[2],c[3],c[4],c[5],c[6]!=0,c[7]!=0,
                    player.posX,player.posY,player.posZ,player.onGround);
        }
    }

    private static final class ClientConnection extends NetHandlerPlayClient {
        EntityPlayerSP attacker;
        int useDamage;
        final List<String> packets = new ArrayList<>();
        ClientConnection(Minecraft mc) { super(mc, null, null, profile(1)); }
        @Override public void addToSendQueue(Packet packet) {
            if (packet instanceof net.minecraft.network.play.client.C08PacketPlayerBlockPlacement) {
                ItemStack stack = ((net.minecraft.network.play.client.C08PacketPlayerBlockPlacement) packet).getStack();
                useDamage = stack == null ? -1 : stack.getItemDamage();
            }
            packets.add(packet.getClass().getSimpleName() + ":" + attacker.motionZ + ":" + attacker.isSprinting());
        }
    }

    private static final class OneEntityWorld extends WorldClient {
        Entity remote;
        OneEntityWorld() { super(null, null, 0, null, null); } // Allocated without world startup.
        @Override public Entity getEntityByID(int id) { return remote; }
        @Override public List<Entity> getEntitiesInAABBexcluding(Entity viewer, AxisAlignedBB bounds,
                Predicate<? super Entity> filter) {
            return bounds.intersectsWith(remote.getEntityBoundingBox()) && filter.apply(remote)
                    ? Collections.singletonList(remote) : Collections.emptyList();
        }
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
        EntityOtherPlayerMP remote = new EntityOtherPlayerMP(world, profile(2)) {
            @Override public boolean isSpectator() { return false; }
        };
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
        checkTargeting(unsafe, mc, client, controller, connection, receiver, remote);
        checkBedwarsInputs(mc, client, controller, connection);
        checkTerrain(mc);
        checkBedwarsDamage(world);
        checkSilentUseClear(mc, controller, connection, args);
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

    private static void checkTargeting(Unsafe unsafe, Minecraft mc, EntityPlayerSP client,
            PlayerControllerMP controller, ClientConnection connection, OneEntityWorld receiver,
            EntityOtherPlayerMP remote) throws Exception {
        EntityRenderer renderer = (EntityRenderer) unsafe.allocateInstance(EntityRenderer.class);
        field(EntityRenderer.class, "mc").set(renderer, mc);
        field(Minecraft.class, "mcProfiler").set(mc, new Profiler());
        mc.theWorld = receiver;
        mc.playerController = controller;
        field(Minecraft.class, "renderViewEntity").set(mc, client);
        client.setPosition(0, 4, 0);
        client.setSprinting(false);
        client.rotationPitch = client.rotationYaw = 0;
        client.rotationYawHead = 25;
        remote.setPosition(0, 4, 2);
        checkPick(renderer, mc, false);
        // The four disputed Lunar click snapshots, relative to their fixed two-block marks.
        for (float[] angles : new float[][]{
                {7.8297076f, 18.095316f, .34798375f},
                {-4.6978145f, 20.531223f, 10.265606f},
                {-6.9597306f, -17.921312f, 9.047651f},
                {9.047674f, 15.48543f, 10.613595f}}) {
            client.rotationYaw = angles[0];
            client.rotationYawHead = angles[1];
            client.rotationPitch = angles[2];
            checkPick(renderer, mc, false);
            client.rotationYawHead = angles[0];
            checkPick(renderer, mc, true);
        }
        client.rotationPitch = client.rotationYaw = 0;
        client.rotationYawHead = 0;
        remote.setPosition(0, 4, 3.375);
        checkPick(renderer, mc, true);
        remote.setPosition(0, 4, 3.40625);
        checkPick(renderer, mc, false);
        remote.setPosition(-.40625, 4, 2);
        checkPick(renderer, mc, false);
        remote.setPosition(-.375, 4, 2);
        checkPick(renderer, mc, true);
        remote.setPosition(.40625, 4, 2);
        checkPick(renderer, mc, false);
        remote.setPosition(.375, 4, 2);
        checkPick(renderer, mc, true);

        // Change the look after picking. Each dispatched press still uses the same cache.
        client.rotationYawHead = 90;
        Method click = Minecraft.class.getDeclaredMethod("clickMouse");
        click.setAccessible(true);
        connection.packets.clear();
        click.invoke(mc);
        click.invoke(mc);
        checkWire(connection, "C0APacketAnimation", "C02PacketUseEntity",
                "C0APacketAnimation", "C02PacketUseEntity");
        // Feed the bindings just as the vanilla mouse poll does. The unmodified
        // gameplay dispatch methods consume a left press before a right press.
        client.inventory.mainInventory[client.inventory.currentItem] = new ItemStack(Items.wooden_sword);
        GameSettings settings = mc.gameSettings = new GameSettings();
        int left = settings.keyBindAttack.getKeyCode(), right = settings.keyBindUseItem.getKeyCode();
        KeyBinding.onTick(left);
        KeyBinding.setKeyBindState(right, true);
        KeyBinding.onTick(right);
        Method use = Minecraft.class.getDeclaredMethod("rightClickMouse");
        use.setAccessible(true);
        connection.packets.clear();
        while (settings.keyBindAttack.isPressed()) click.invoke(mc);
        // Aim at air for use so entity interaction cannot consume the right press.
        mc.objectMouseOver = new MovingObjectPosition(MovingObjectPosition.MovingObjectType.MISS,
                new Vec3(0, 5, 1), null, new BlockPos(0, 5, 1));
        while (settings.keyBindUseItem.isPressed()) use.invoke(mc);
        KeyBinding.setKeyBindState(right, false);
        checkWire(connection, "C0APacketAnimation", "C02PacketUseEntity", "C08PacketPlayerBlockPlacement");
        if (client.getHeldItem().getItemDamage() != 1 || connection.useDamage != 1 || !client.isBlocking()) {
            throw new AssertionError("Predicted successful sword wear must precede C08");
        }
        controller.onStoppedUsingItem(client);
        client.inventory.mainInventory[client.inventory.currentItem] = null;
        checkPick(renderer, mc, false);
        connection.packets.clear();
        click.invoke(mc);
        click.invoke(mc);
        checkWire(connection, "C0APacketAnimation");
        if (field(Minecraft.class, "leftClickCounter").getInt(mc) != 10) {
            throw new AssertionError("First miss did not set the counter before the second dispatch");
        }
        System.out.println("targeting: mapped head yaw, reach and lateral brackets, repeated cache and miss suppression");
    }

    private static void checkPick(EntityRenderer renderer, Minecraft mc, boolean entity) {
        renderer.getMouseOver(1.0f);
        boolean picked = mc.objectMouseOver != null
                && mc.objectMouseOver.typeOfHit == MovingObjectPosition.MovingObjectType.ENTITY;
        if (picked != entity) throw new AssertionError("Expected entity pick: " + entity);
    }

    private static void checkBedwarsInputs(Minecraft mc, EntityPlayerSP client,
            PlayerControllerMP controller, ClientConnection connection) throws Exception {
        GameSettings settings = new GameSettings();
        MovementInputFromOptions input = new MovementInputFromOptions(settings);
        client.movementInput = input;
        KeyBinding.setKeyBindState(settings.keyBindForward.getKeyCode(), true);
        KeyBinding.setKeyBindState(settings.keyBindLeft.getKeyCode(), true);
        KeyBinding.setKeyBindState(settings.keyBindSneak.getKeyCode(), true);
        KeyBinding.setKeyBindState(settings.keyBindJump.getKeyCode(), true);
        input.updatePlayerMoveState();
        if (input.moveForward != .3f || input.moveStrafe != .3f || !input.jump
                || client.getEyeHeight() != 1.62f - .08f) {
            throw new AssertionError("Mapped sneak axes, jump or eye height changed");
        }
        Method walking = EntityPlayerSP.class.getDeclaredMethod("onUpdateWalkingPlayer");
        walking.setAccessible(true);
        connection.packets.clear();
        walking.invoke(client);
        checkWire(connection, "C0BPacketEntityAction", "C04PacketPlayerPosition");
        KeyBinding.setKeyBindState(settings.keyBindSneak.getKeyCode(), false);
        input.updatePlayerMoveState();
        if (input.moveForward != 1 || client.getEyeHeight() != 1.62f) {
            throw new AssertionError("Mapped sneak release did not restore input and eye height");
        }

        Method use = Minecraft.class.getDeclaredMethod("rightClickMouse");
        use.setAccessible(true);
        int slot = client.inventory.currentItem + 1;
        client.inventory.currentItem = slot;
        client.inventory.mainInventory[slot] = new ItemStack(Items.iron_sword);
        mc.objectMouseOver = new MovingObjectPosition(MovingObjectPosition.MovingObjectType.MISS,
                new Vec3(0, 5, 4), null, BlockPos.ORIGIN);
        connection.packets.clear();
        use.invoke(mc);
        checkWire(connection, "C09PacketHeldItemChange", "C08PacketPlayerBlockPlacement");
        if (!client.isBlocking() || field(Minecraft.class, "rightClickDelayTimer").getInt(mc) != 4) {
            throw new AssertionError("Mapped sword use did not set block or use delay");
        }
        // Even a same-type correction replaces the selected object without
        // immediately clearing itemInUse in the network handler.
        field(Minecraft.class, "mcThread").set(mc, Thread.currentThread());
        ItemStack active = client.getItemInUse();
        connection.packets.clear();
        connection.handleSetSlot(new S2FPacketSetSlot(0, slot + 36, new ItemStack(Items.iron_sword, 1, 1)));
        checkWire(connection);
        if (!client.isBlocking() || client.getItemInUse() != active
                || client.getHeldItem() == active || client.getHeldItem().getItem() != active.getItem()) {
            throw new AssertionError("Mapped S2F did not replace only the selected stack");
        }
        connection.packets.clear();
        controller.onStoppedUsingItem(client);
        checkWire(connection, "C07PacketPlayerDigging");
        if (client.isUsingItem()) throw new AssertionError("Mapped use release left active item");
        int[][] points = {{1, 3, 2, 1}, {2, 5, 4, 1}, {2, 6, 5, 2}, {3, 8, 6, 3}};
        ArmorMaterial[] materials = {ArmorMaterial.LEATHER, ArmorMaterial.CHAIN,
                ArmorMaterial.IRON, ArmorMaterial.DIAMOND};
        for (int i = 0; i < materials.length; i++) {
            for (int slotIndex = 0; slotIndex < 4; slotIndex++) {
                if (materials[i].getDamageReductionAmount(slotIndex) != points[i][slotIndex]) {
                    throw new AssertionError("Mapped armor points differ");
                }
            }
        }
        System.out.println("bedwars: sneak axes, eye height and packet, sword use/release and cooldown, armor slot points");
    }

    /** Isolates the captured two-tick use boundary in stock client methods. */
    private static void checkSilentUseClear(Minecraft mc, PlayerControllerMP controller,
            ClientConnection connection, String[] args) throws Exception {
        FlatWorld world = new FlatWorld() {
            @Override public boolean isBlockLoaded(BlockPos pos, boolean allowEmpty) { return true; }
            @Override protected boolean isChunkLoaded(int x, int z, boolean allowEmpty) { return true; }
            @Override public net.minecraft.world.chunk.Chunk getChunkFromChunkCoords(int x, int z) {
                net.minecraft.world.chunk.Chunk chunk = new net.minecraft.world.chunk.Chunk(this, x, z);
                chunk.setChunkLoaded(true);
                return chunk;
            }
            @Override public IBlockState getBlockState(BlockPos pos) {
                return (pos.getY() < 4 ? Blocks.stone : Blocks.air).getDefaultState();
            }
            @Override public List<AxisAlignedBB> getCollidingBoundingBoxes(Entity player, AxisAlignedBB box) {
                AxisAlignedBB floor = new AxisAlignedBB(-500, 3, -700, -400, 4, -500);
                return box.intersectsWith(floor) ? Collections.singletonList(floor) : Collections.emptyList();
            }
        };
        EntityPlayerSP local = new EntityPlayerSP(mc, world, connection, new StatFileWriter()) {
            @Override public boolean isSpectator() { return false; }
            @Override public boolean isInWater() { return false; }
        };
        EntityPlayerSP previous = mc.thePlayer;
        mc.thePlayer = connection.attacker = local;
        mc.gameSettings = new GameSettings();
        local.movementInput = new MovementInputFromOptions(mc.gameSettings);
        local.inventory.mainInventory[0] = new ItemStack(Items.wooden_sword);
        local.setPosition(-443.576, 5.016, -619.791);
        ItemStack held = local.getHeldItem();
        local.setItemInUse(held, held.getMaxItemUseDuration());
        connection.handleSetSlot(new S2FPacketSetSlot(0, 36, new ItemStack(Items.wooden_sword, 1, held.getItemDamage())));
        if (held == local.getHeldItem() || !local.isBlocking()) {
            throw new AssertionError("Expected the stock slot handler to replace the selected active stack");
        }
        connection.packets.clear();
        local.onUpdate();
        if (local.isUsingItem() || connection.packets.stream().anyMatch(s -> s.startsWith("C07"))) {
            throw new AssertionError("Inventory identity clear must emit no release " + connection.packets);
        }
        local.setItemInUse(local.getHeldItem(), 72000);
        connection.packets.clear();
        controller.onStoppedUsingItem(local);
        checkWire(connection, "C09PacketHeldItemChange", "C07PacketPlayerDigging");
        if (args.length > 0) {
            field(Minecraft.class, "renderViewEntity").set(mc, local);
            replayCapture(mc, local, args[0]);
            field(Minecraft.class, "renderViewEntity").set(mc, previous);
        }
        mc.thePlayer = connection.attacker = previous;
        System.out.println("stock use boundary: replacement silently clears local use, explicit release sends C07");
    }

    private static void replayCapture(Minecraft mc, EntityPlayerSP player, String path) throws Exception {
        List<String> lines = java.nio.file.Files.readAllLines(java.nio.file.Paths.get(path));
        String[] initial = lines.get(0).split(" ");
        player.setPosition(Double.parseDouble(initial[0]), Double.parseDouble(initial[1]),
                Double.parseDouble(initial[2]));
        player.motionX = Double.parseDouble(initial[3]);
        player.motionY = Double.parseDouble(initial[4]);
        player.motionZ = Double.parseDouble(initial[5]);
        player.onGround = true;
        player.setSprinting(true);
        GameSettings settings = mc.gameSettings;
        KeyBinding.setKeyBindState(settings.keyBindForward.getKeyCode(), true);
        KeyBinding.setKeyBindState(settings.keyBindSprint.getKeyCode(), true);
        for (String line : lines.subList(1, lines.size())) {
            String[] step = line.split(" ");
            player.rotationYaw = Float.parseFloat(step[1]);
            KeyBinding.setKeyBindState(settings.keyBindJump.getKeyCode(), Boolean.parseBoolean(step[2]));
            player.onUpdate();
            System.out.println("capture " + step[0] + " " + player.posX + " " + player.posY + " " + player.posZ
                    + " " + player.motionX + " " + player.motionY + " " + player.motionZ);
        }
    }

    private static void checkWire(ClientConnection connection, String... expected) {
        List<String> names = new ArrayList<>();
        for (String row : connection.packets) names.add(row.substring(0, row.indexOf(':')));
        if (!names.equals(java.util.Arrays.asList(expected))) throw new AssertionError(names);
    }

    private static void checkBedwarsDamage(FlatWorld world) throws Exception {
        EntityPlayer defender = new EntityPlayer(world, profile(3)) {
            @Override public boolean isSpectator() { return false; }
            @Override public boolean isOnLadder() { return false; }
        };
        EntityPlayer attacker = new EntityPlayer(world, profile(4)) {
            @Override public boolean isSpectator() { return false; }
        };
        DamageSource melee = DamageSource.causePlayerDamage(attacker);
        Method damage = EntityPlayer.class.getDeclaredMethod("damageEntity", DamageSource.class, float.class);
        damage.setAccessible(true);
        defender.inventory.armorInventory[3] = new ItemStack(Items.leather_helmet);
        defender.inventory.armorInventory[2] = new ItemStack(Items.leather_chestplate);
        defender.inventory.armorInventory[1] = new ItemStack(Items.iron_leggings);
        defender.inventory.armorInventory[0] = new ItemStack(Items.iron_boots);
        ItemStack sword = new ItemStack(Items.iron_sword);
        defender.inventory.mainInventory[0] = sword;
        for (boolean blocking : new boolean[]{false, true}) {
            if (blocking) defender.setItemInUse(sword, sword.getMaxItemUseDuration());
            defender.setHealth(20);
            damage.invoke(defender, melee, 7f);
            float expected = 20 - (blocking ? 4 : 7) * 14 / 25f;
            if (Math.abs(defender.getHealth() - expected) > 1e-6) {
                throw new AssertionError("Mapped armor and block mitigation " + defender.getHealth());
            }
        }

        // Establish the enchantment helpers independently of the simulator.
        ItemStack enchanted = new ItemStack(Items.iron_sword);
        enchanted.addEnchantment(Enchantment.sharpness, 1);
        enchanted.addEnchantment(Enchantment.knockback, 2);
        attacker.inventory.mainInventory[0] = enchanted;
        if (EnchantmentHelper.getModifierForCreature(enchanted, EnumCreatureAttribute.UNDEFINED) != 1.25f
                || EnchantmentHelper.getKnockbackModifier(attacker) != 2) {
            throw new AssertionError("Mapped Sharpness or Knockback level differs");
        }
        int[] epf = {1, 2, 3, 5};
        for (int level = 1; level <= 4; level++) {
            if (Enchantment.protection.calcModifierDamage(level, melee) != epf[level - 1]) {
                throw new AssertionError("Mapped Protection EPF differs");
            }
        }
        System.out.println("bedwars damage: mixed armor/block, Sharpness I, Knockback II and raw Protection EPF");
    }

    private static Field field(Class<?> owner, String name) throws Exception {
        Field f = owner.getDeclaredField(name);
        f.setAccessible(true);
        return f;
    }
}
