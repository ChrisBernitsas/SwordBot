package com.example;

import java.lang.reflect.Field;
import java.util.ArrayList;
import java.util.IdentityHashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import com.google.gson.JsonArray;
import com.google.gson.JsonNull;
import com.google.gson.JsonObject;
import net.minecraft.block.Block;
import net.minecraft.block.state.IBlockState;
import net.minecraft.client.Minecraft;
import net.minecraft.client.entity.EntityPlayerSP;
import net.minecraft.client.gui.inventory.GuiContainer;
import net.minecraft.client.multiplayer.ChunkProviderClient;
import net.minecraft.client.multiplayer.WorldClient;
import net.minecraft.enchantment.EnchantmentHelper;
import net.minecraft.entity.Entity;
import net.minecraft.entity.EntityList;
import net.minecraft.entity.EntityLivingBase;
import net.minecraft.entity.item.EntityItem;
import net.minecraft.entity.player.EntityPlayer;
import net.minecraft.inventory.Container;
import net.minecraft.inventory.Slot;
import net.minecraft.item.Item;
import net.minecraft.item.ItemStack;
import net.minecraft.util.BlockPos;
import net.minecraft.world.IWorldAccess;
import net.minecraft.world.chunk.Chunk;
import net.minecraft.world.chunk.storage.ExtendedBlockStorage;

/** Samples the loaded client world on its owner thread. Never requests a chunk or container. */
final class UnifiedCapture implements IWorldAccess {
    private final WorldClient world;
    private final RecordingEvents events;
    private final ChunkProviderClient provider;
    private final List<?> loaded;
    private final Map<Chunk, Snapshot> snapshots = new LinkedHashMap<>();
    private final Map<Entity, Long> entities = new IdentityHashMap<>();
    private long generation, entityGeneration;
    private String lastInventory;
    private final int dimension;
    private Boolean sprint, blocking;
    private boolean closed;

    private static final class Snapshot {
        final long generation;
        boolean copied;
        Snapshot(long generation) { this.generation = generation; }
    }

    UnifiedCapture(WorldClient world, RecordingEvents events) throws ReflectiveOperationException {
        this.world = world;
        this.events = events;
        provider = (ChunkProviderClient) world.getChunkProvider();
        Field listing = null;
        for (Field field : ChunkProviderClient.class.getDeclaredFields()) {
            if (List.class.isAssignableFrom(field.getType())) {
                if (listing != null) throw new IllegalStateException("Ambiguous client chunk list");
                listing = field;
            }
        }
        if (listing == null) throw new IllegalStateException("Client chunk list unavailable");
        listing.setAccessible(true);
        loaded = (List<?>) listing.get(provider);
        dimension = world.provider.getDimensionId();
        world.addWorldAccess(this);
    }

    void close() {
        closed = true;
        world.removeWorldAccess(this);
    }

    void tick(Minecraft mc, int tick) {
        String clock = ",\"tick\":" + tick;
        for (java.util.Iterator<Map.Entry<Chunk, Snapshot>> it = snapshots.entrySet().iterator(); it.hasNext();) {
            Map.Entry<Chunk, Snapshot> entry = it.next();
            Chunk chunk = entry.getKey();
            if (provider.provideChunk(chunk.xPosition, chunk.zPosition) == chunk) continue;
            events.add("chunk_snapshot_unloaded", scope(chunk, entry.getValue()) + clock);
            it.remove();
        }
        List<Chunk> current = new ArrayList<>(loaded.size());
        for (Object entry : loaded) {
            Chunk chunk = (Chunk) entry;
            if (provider.provideChunk(chunk.xPosition, chunk.zPosition) != chunk) continue;
            current.add(chunk);
            if (snapshots.containsKey(chunk)) continue;
            Snapshot snapshot = new Snapshot(++generation);
            snapshots.put(chunk, snapshot);
            events.add("chunk_snapshot_scheduled", scope(chunk, snapshot) + clock);
        }
        int budget = 2;
        for (Chunk chunk : current) {
            Snapshot snapshot = snapshots.get(chunk);
            if (snapshot == null || snapshot.copied) continue;
            writeChunk(chunk, snapshot, clock);
            if (--budget == 0) break;
        }
        EntityPlayerSP own = mc.thePlayer;
        if (sprint == null || sprint != own.isSprinting() || blocking != own.isBlocking()) {
            sprint = own.isSprinting();
            blocking = own.isBlocking();
            events.add("local_combat_state_observed", clock + ",\"sprinting\":" + sprint
                    + ",\"blocking\":" + blocking + ",\"using_item\":" + own.isUsingItem());
        }
        writeEntities(own, clock);
        writeInventory(mc, clock);
    }

    private void writeChunk(Chunk chunk, Snapshot snapshot, String clock) {
        String base = scope(chunk, snapshot) + clock;
        ExtendedBlockStorage[] sections = chunk.getBlockStorageArray();
        for (int section = 0; section < sections.length; section++) {
            char[] states = sections[section] == null ? null : sections[section].getData();
            events.add("chunk_snapshot_section_captured", base + ",\"section_index\":" + section
                    + ",\"section_y\":" + 16 * section + TerrainSectionEncoding.fields(states));
        }
        events.add("chunk_snapshot_completed", base + ",\"captured_sections\":" + sections.length);
        snapshot.copied = true;
    }

    void refreshChunk(int x, int z) {
        if (closed) return;
        Chunk chunk = provider.provideChunk(x, z);
        Snapshot prior = snapshots.get(chunk);
        if (prior != null && prior.copied) {
            events.add("chunk_snapshot_unloaded", scope(chunk, prior) + ",\"reason\":\"chunk_data_replaced\"");
            snapshots.remove(chunk);
        }
    }

    private String scope(Chunk chunk, Snapshot snapshot) {
        return ",\"source\":\"client_world\",\"dimension\":" + dimension
                + ",\"chunk_x\":" + chunk.xPosition + ",\"chunk_z\":" + chunk.zPosition
                + ",\"load_generation\":" + snapshot.generation + ",\"snapshot_schema_version\":1";
    }

    @Override public void markBlockForUpdate(BlockPos pos) {
        if (closed || !world.isBlockLoaded(pos)) return;
        try {
            writeBlock(pos);
        } catch (RuntimeException error) {
            events.add("capture_gap", ",\"reason\":\"block_callback_failed\"");
            events.finish("capture_error");
        }
    }

    private void writeBlock(BlockPos pos) {
        Chunk chunk = provider.provideChunk(pos.getX() >> 4, pos.getZ() >> 4);
        Snapshot snapshot = snapshots.get(chunk);
        if (snapshot == null) return; // The pending baseline will include this block.
        IBlockState state = world.getBlockState(pos);
        Block block = state.getBlock();
        events.add("chunk_snapshot_block_reconciled", scope(chunk, snapshot) + position(pos)
                + ",\"runtime_state_id\":" + Block.BLOCK_STATE_IDS.get(state)
                + ",\"block_id\":" + Block.getIdFromBlock(block)
                + ",\"block_metadata\":" + block.getMetaFromState(state));
    }

    static String position(BlockPos pos) {
        return ",\"x\":" + pos.getX() + ",\"y\":" + pos.getY() + ",\"z\":" + pos.getZ();
    }

    private void writeEntities(EntityPlayerSP own, String clock) {
        Map<Entity, Long> current = new IdentityHashMap<>();
        for (Entity entity : world.loadedEntityList) sampleEntity(entity, current, clock);
        if (!current.containsKey(own)) sampleEntity(own, current, clock);
        for (Map.Entry<Entity, Long> previous : entities.entrySet())
            if (!current.containsKey(previous.getKey())) events.add("entity_unloaded_observed", clock
                    + ",\"id\":" + previous.getKey().getEntityId() + ",\"generation\":" + previous.getValue());
        entities.clear();
        entities.putAll(current);
    }

    private void sampleEntity(Entity entity, Map<Entity, Long> current, String clock) {
        if (current.containsKey(entity)) return;
        Long existing = entities.get(entity);
        long instance = existing == null ? ++entityGeneration : existing;
        current.put(entity, instance);
        JsonObject state = new JsonObject();
        state.addProperty("id", entity.getEntityId());
        state.addProperty("generation", instance);
        String type = entity instanceof EntityPlayer ? "Player" : EntityList.getEntityString(entity);
        state.addProperty("entity_type", type == null ? "unmapped" : type);
        state.add("pos", vector(entity.posX, entity.posY, entity.posZ));
        state.add("motion", vector(entity.motionX, entity.motionY, entity.motionZ));
        state.addProperty("yaw", entity.rotationYaw);
        state.addProperty("previous_yaw", entity.prevRotationYaw);
        state.addProperty("pitch", entity.rotationPitch);
        state.addProperty("ground", entity.onGround);
        state.addProperty("sprinting", entity.isSprinting());
        state.addProperty("sneaking", entity.isSneaking());
        state.addProperty("invisible", entity.isInvisible());
        if (entity instanceof EntityLivingBase) {
            EntityLivingBase living = (EntityLivingBase) entity;
            state.addProperty("head_yaw", living.rotationYawHead);
            state.addProperty("render_body_yaw", living.renderYawOffset);
            state.addProperty("hurt", living.hurtTime);
            state.addProperty("health", living.getHealth());
            state.addProperty("swing_ticks", living.isSwingInProgress ? living.swingProgressInt : 0);
            JsonArray equipment = new JsonArray();
            for (int slot = 0; slot < 5; slot++) equipment.add(stack(living.getEquipmentInSlot(slot)));
            state.add("equipment", equipment);
        }
        if (entity instanceof EntityPlayer) state.addProperty("blocking", ((EntityPlayer) entity).isBlocking());
        if (entity instanceof EntityItem) state.add("item", stack(((EntityItem) entity).getEntityItem()));
        events.add("entity_state_observed", clock + ",\"entity\":" + state);
    }

    private void writeInventory(Minecraft mc, String clock) {
        EntityPlayerSP own = mc.thePlayer;
        JsonObject view = new JsonObject();
        view.addProperty("selected_slot", own.inventory.currentItem);
        JsonArray main = new JsonArray();
        for (ItemStack item : own.inventory.mainInventory) main.add(stack(item));
        view.add("main", main);
        JsonArray armor = new JsonArray();
        for (ItemStack item : own.inventory.armorInventory) armor.add(stack(item));
        view.add("armor", armor);
        view.add("cursor", stack(own.inventory.getItemStack()));
        if (mc.currentScreen instanceof GuiContainer) {
            Container container = ((GuiContainer) mc.currentScreen).inventorySlots;
            view.addProperty("window_id", container.windowId);
            JsonArray slots = new JsonArray();
            for (Slot slot : container.inventorySlots) slots.add(stack(slot.getStack()));
            view.add("window_slots", slots);
        }
        String serialized = view.toString();
        if (!serialized.equals(lastInventory)) {
            lastInventory = serialized;
            events.add("inventory_state_observed", clock + ",\"inventory\":" + serialized);
        }
    }

    private static JsonArray vector(double x, double y, double z) {
        JsonArray result = new JsonArray();
        for (double value : new double[] {x, y, z})
            result.add(Double.isFinite(value) ? new com.google.gson.JsonPrimitive(value) : JsonNull.INSTANCE);
        return result;
    }

    private static com.google.gson.JsonElement stack(ItemStack item) {
        if (item == null) return JsonNull.INSTANCE;
        JsonObject stack = new JsonObject();
        stack.addProperty("item", Item.getIdFromItem(item.getItem()));
        stack.addProperty("count", item.stackSize);
        stack.addProperty("damage", item.getItemDamage());
        JsonObject enchants = new JsonObject();
        for (Map.Entry<Integer, Integer> e : EnchantmentHelper.getEnchantments(item).entrySet())
            enchants.addProperty(e.getKey().toString(), e.getValue());
        if (enchants.entrySet().size() != 0) stack.add("enchantments", enchants);
        return stack;
    }

    @Override public void notifyLightSet(BlockPos pos) {}
    @Override public void markBlockRangeForRenderUpdate(int a, int b, int c, int d, int e, int f) {}
    @Override public void playSound(String s, double x, double y, double z, float volume, float pitch) {}
    @Override public void playSoundToNearExcept(EntityPlayer p, String s, double x, double y, double z, float volume, float pitch) {}
    @Override public void spawnParticle(int id, boolean far, double x, double y, double z, double vx, double vy, double vz, int... args) {}
    @Override public void onEntityAdded(Entity entity) {}
    @Override public void onEntityRemoved(Entity entity) {}
    @Override public void playRecord(String s, BlockPos pos) {}
    @Override public void broadcastSound(int id, BlockPos pos, int data) {}
    @Override public void playAuxSFX(EntityPlayer p, int id, BlockPos pos, int data) {}
    @Override public void sendBlockBreakProgress(int id, BlockPos pos, int progress) {}
}
