package com.example;

import java.lang.reflect.Field;

import io.netty.channel.Channel;
import io.netty.channel.ChannelHandlerContext;
import io.netty.channel.ChannelInboundHandlerAdapter;
import net.minecraft.client.Minecraft;
import net.minecraft.client.entity.EntityPlayerSP;
import net.minecraft.entity.EntityLivingBase;
import net.minecraft.entity.player.EntityPlayer;
import net.minecraft.item.Item;
import net.minecraft.item.ItemArmor;
import net.minecraft.item.ItemStack;
import net.minecraft.network.play.server.S06PacketUpdateHealth;
import net.minecraft.network.play.server.S0BPacketAnimation;
import net.minecraft.network.play.server.S12PacketEntityVelocity;
import net.minecraft.network.play.server.S14PacketEntity;
import net.minecraft.network.play.server.S18PacketEntityTeleport;
import net.minecraft.network.play.server.S19PacketEntityHeadLook;
import net.minecraft.util.BlockPos;
import net.minecraft.world.chunk.Chunk;

/** Observe only the bot's client. Packet feedback follows the ordinary handler on its task queue. */
final class V2LiveInput extends ChannelInboundHandlerAdapter {
    private static final String HANDLER = "swordbot_v2_feedback";
    private final Minecraft mc;
    private final Channel channel;
    private final int ownId, targetId;
    private final Field jumpTicks = field(EntityLivingBase.class, "jumpTicks", "field_70773_bE", "f_72766308");
    private final Field miss = field(Minecraft.class, "leftClickCounter", "field_71429_W", "f_12143847");
    private final Field useRetry = field(Minecraft.class, "rightClickDelayTimer", "field_71467_ac", "f_98934656");
    private boolean closed, headSeen, previous, firstDecision;
    private double tx, ty, tz, lastY;
    private float fall;
    private boolean fallKnown;
    private int swingCount, velocityCount;
    private long swingAt = Long.MIN_VALUE, damageAt = Long.MIN_VALUE,
            velocityAt = Long.MIN_VALUE, poseAt = Long.MIN_VALUE;
    private double health, damage;
    private final double[] wire = new double[3];

    V2LiveInput(Minecraft mc, Channel channel, EntityPlayer target) {
        this.mc = mc;
        this.channel = channel;
        ownId = mc.thePlayer.getEntityId();
        targetId = target.getEntityId();
        health = mc.thePlayer.getHealth();
        if (channel == null || !channel.isActive()) throw new IllegalArgumentException("V2 requires an active scoped socket");
        channel.pipeline().addBefore("packet_handler", HANDLER, this);
    }

    void close() {
        closed = true;
        if (channel.pipeline().context(this) != null) channel.pipeline().remove(this);
    }

    private static Field field(Class<?> type, String... names) {
        for (String name : names) {
            try {
                Field field = type.getDeclaredField(name);
                field.setAccessible(true);
                return field;
            } catch (NoSuchFieldException ignored) { }
        }
        return null;
    }

    private static int counter(Field field, Object owner) {
        if (field == null) return 0;
        try { return field.getInt(owner); }
        catch (IllegalAccessException e) { throw new IllegalStateException(e); }
    }

    boolean hasCounters() { return jumpTicks != null && miss != null && useRetry != null; }

    String missingCounters() {
        java.util.StringJoiner missing = new java.util.StringJoiner(", ");
        if (jumpTicks == null) missing.add("jump cooldown");
        if (miss == null) missing.add("miss counter");
        if (useRetry == null) missing.add("right-click delay");
        return missing.toString();
    }

    @Override public void channelRead(ChannelHandlerContext context, Object msg) throws Exception {
        // Vanilla enqueues its apply task before we enqueue the feedback update.
        super.channelRead(context, msg);
        if (msg instanceof S06PacketUpdateHealth) {
            float updated = ((S06PacketUpdateHealth) msg).getHealth();
            mc.addScheduledTask(() -> {
                if (closed) return;
                if (updated < health) {
                    damage += health - updated;
                    damageAt = System.nanoTime();
                }
                health = updated;
            });
        } else if (msg instanceof S12PacketEntityVelocity) {
            S12PacketEntityVelocity p = (S12PacketEntityVelocity) msg;
            if (p.getEntityID() != ownId) return;
            int x = p.getMotionX(), y = p.getMotionY(), z = p.getMotionZ();
            mc.addScheduledTask(() -> {
                if (closed) return;
                wire[0] = x / 8000.;
                wire[1] = y / 8000.;
                wire[2] = z / 8000.;
                velocityCount++;
                velocityAt = System.nanoTime();
            });
        } else if (msg instanceof S0BPacketAnimation) {
            S0BPacketAnimation p = (S0BPacketAnimation) msg;
            if (p.getEntityID() != targetId || p.getAnimationType() != 0) return;
            mc.addScheduledTask(() -> {
                if (closed) return;
                swingCount++;
                swingAt = System.nanoTime();
            });
        } else {
            boolean head = msg instanceof S19PacketEntityHeadLook;
            if (!head && !(msg instanceof S14PacketEntity) && !(msg instanceof S18PacketEntityTeleport)) return;
            int entity;
            if (msg instanceof S18PacketEntityTeleport) entity = ((S18PacketEntityTeleport) msg).getEntityId();
            else entity = Recorder.packetEntityId((net.minecraft.network.Packet<?>) msg);
            if (entity != targetId) return;
            mc.addScheduledTask(() -> {
                if (closed) return;
                if (head) headSeen = true;
                else poseAt = System.nanoTime();
            });
        }
    }

    private static void age(double[] result, int offset, long now, long stamp) {
        if (stamp == Long.MIN_VALUE) return;
        result[offset] = 1;
        result[offset + 1] = (now - stamp) / 1e9;
    }

    private static int itemId(ItemStack item) { return item == null ? 0 : Item.getIdFromItem(item.getItem()); }

    private static void equipment(double[] row, int offset, EntityPlayer player) {
        row[offset] = 1;
        int held = itemId(player.getHeldItem());
        int[] swords = {0, 268, 283, 272, 267, 276};
        for (int i = 0; i < swords.length; i++) row[offset + 1 + i] = held == swords[i] ? 1 : 0;
        for (int slot = 0; slot < 4; slot++) {
            ItemStack stack = player.getCurrentArmor(3 - slot);
            int material = 0;
            if (stack != null && stack.getItem() instanceof ItemArmor) {
                switch (((ItemArmor) stack.getItem()).getArmorMaterial()) {
                    case LEATHER: material = 1; break;
                    case CHAIN: material = 2; break;
                    case IRON: material = 3; break;
                    case DIAMOND: material = 4; break;
                    default: continue;
                }
            }
            row[offset + 7 + slot * 5 + material] = 1;
        }
    }

    boolean firstDecision() { return firstDecision; }

    float[] observe(V2Policy policy, long now, EntityPlayerSP own, EntityPlayer remote) {
        firstDecision = !previous;
        double dx = remote.posX - own.posX, dy = remote.posY - own.posY, dz = remote.posZ - own.posZ;
        double[] pose = {dx, dy, dz, own.motionX, own.motionY, own.motionZ,
                previous ? remote.posX - tx : 0, previous ? remote.posY - ty : 0,
                previous ? remote.posZ - tz : 0, own.rotationYaw, remote.rotationYaw,
                headSeen ? remote.rotationYawHead : own.rotationYaw};
        double[] c = new double[V2Policy.CURRENT];
        int jump = counter(jumpTicks, own);
        c[16] = previous ? 1 : 0;
        c[17] = headSeen ? 1 : 0;
        c[18] = own.rotationPitch / 90.;
        c[19] = remote.rotationPitch / 90.;
        double eye = own.posY + own.getEyeHeight();
        double aimY = Math.min(Math.max(eye, remote.posY + .4), remote.posY + 1.5);
        c[20] = (-Math.toDegrees(Math.atan2(aimY - eye, Math.sqrt(dx * dx + dz * dz))) - own.rotationPitch) / 90.;
        c[21] = own.getHealth() / 20.;
        c[22] = own.hurtTime / 10.;
        c[23] = remote.hurtTime / 10.;
        c[24] = own.onGround ? 1 : 0;
        c[25] = remote.onGround ? 1 : 0;
        c[26] = own.isSprinting() ? 1 : 0;
        c[27] = remote.isSprinting() ? 1 : 0;
        c[28] = own.isSneaking() ? 1 : 0;
        c[29] = remote.isSneaking() ? 1 : 0;
        c[30] = own.isBlocking() ? 1 : 0;
        c[31] = remote.isBlocking() ? 1 : 0;
        c[32] = jump / 10.;
        c[33] = own.onGround && jump <= 1 ? 1 : 0;
        if (own.onGround) {
            fall = 0;
            fallKnown = true;
        } else if (fallKnown && previous) {
            fall = (float) (fall + Math.max(0, lastY - own.posY));
        }
        lastY = own.posY;
        c[34] = fall;
        c[35] = fallKnown ? 1 : 0;
        c[36] = counter(miss, mc) / 10.;
        c[37] = counter(useRetry, mc) / 4.;
        c[38] = remote.isSwingInProgress ? 1 : 0;
        c[39] = remote.isSwingInProgress ? remote.swingProgressInt / 6. : 0;
        c[40] = swingCount;
        age(c, 41, now, swingAt);
        c[43] = damage / 20.;
        age(c, 44, now, damageAt);
        c[46] = velocityCount;
        age(c, 47, now, velocityAt);
        System.arraycopy(wire, 0, c, 49, wire.length);
        age(c, 52, now, poseAt);
        // Sustained V2 was trained with RTT estimates marked unknown.
        equipment(c, 63, own);
        equipment(c, 90, remote);
        tx = remote.posX;
        ty = remote.posY;
        tz = remote.posZ;
        previous = true;
        swingCount = velocityCount = 0;
        damage = 0;
        float[] combat = policy.observe(now, c, pose);
        if (policy.terrainWidth == 0) return combat;
        float[] patch = policy.terrainPatch(own.posX, own.posY, own.posZ, (x, y, z) -> {
            BlockPos pos = new BlockPos(x, y, z);
            if (policy.multiscale) {
                if (y < 0 || y >= 256) return 1;
                Chunk chunk = mc.theWorld.getChunkFromChunkCoords(x >> 4, z >> 4);
                if (chunk.isEmpty()) return 0;
                return chunk.getBlock(x & 15, y, z & 15).isFullCube() ? 2 : 1;
            }
            if (!mc.theWorld.isBlockLoaded(pos)) return 0;
            return mc.theWorld.getBlockState(pos).getBlock().isFullCube() ? 2 : 1;
        });
        if (policy.multiscale) {
            policy.encodeSupport(patch, own.posX, own.posY, own.posZ,
                    new double[] {remote.posX, remote.posY, remote.posZ}, (x, z, minY, maxY) -> {
                // The 1.8.9 client provider reports chunkExists even for its EmptyChunk sentinel.
                Chunk chunk = mc.theWorld.getChunkFromChunkCoords(x >> 4, z >> 4);
                if (chunk.isEmpty()) return TerrainSupport.UNKNOWN;
                for (int y = Math.min(255, maxY); y >= Math.max(0, minY); y--)
                    if (chunk.getBlock(x & 15, y, z & 15).isFullCube()) return y + 1;
                return minY;
            });
        }
        return policy.withTerrain(combat, patch);
    }
}
