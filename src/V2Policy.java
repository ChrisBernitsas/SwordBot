package com.example;

import java.io.DataInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.ArrayDeque;
import java.util.Arrays;
import java.util.Deque;

/** Local inference and decision history for an independent flat-bedwars-v2 actor. */
final class V2Policy {
    static final int CURRENT = 117, HISTORY = 33, HEADS = 9;
    private static final long SECOND = RollingClicks.SECOND;
    private static final int[] HISTORY_COLUMNS = {0, 1, 2, 3, 10, 11, 20, 24, 25, 26, 30, 31, 40,
            43, 46, 49, 50, 51, 34, 22, 23};
    private final RollingClicks clicks;
    private final Deque<History> history = new ArrayDeque<>();
    final int[] yaw, pitch, sizes;
    final int cap, depth, terrainRadius, terrainWidth;
    final boolean multiscale;
    private final int localWidth;
    private final Layer first, second, output, terrainHidden, terrainOutput, supportHidden, supportOutput;
    private long now;
    private int remaining;
    private float[] features;

    private static final class Layer {
        final float[][] weights;
        final float[] bias;
        Layer(DataInputStream in, int inputs, int outputs) throws IOException {
            weights = new float[outputs][inputs];
            bias = new float[outputs];
            for (float[] row : weights) for (int i = 0; i < inputs; i++) row[i] = in.readFloat();
            for (int i = 0; i < outputs; i++) bias[i] = in.readFloat();
        }
        float[] apply(float[] input, boolean activation) {
            float[] result = new float[bias.length];
            for (int i = 0; i < result.length; i++) {
                double sum = bias[i];
                for (int j = 0; j < weights[i].length; j++) sum += (double) weights[i][j] * input[j];
                result[i] = activation ? (float) Math.tanh((float) sum) : (float) sum;
            }
            return result;
        }
    }

    private static final class History {
        final long stamp;
        final float[] row;
        History(long stamp, float[] row) { this.stamp = stamp; this.row = row; }
    }

    static V2Policy load(InputStream raw, int roundCps) throws IOException {
        if (raw == null) throw new IOException("Missing bundled sustained V2 policy");
        try (DataInputStream input = new DataInputStream(raw)) { return new V2Policy(input, roundCps); }
    }

    private V2Policy(DataInputStream in, int roundCps) throws IOException {
        if (in.readInt() != 0x53425632) throw new IOException("Invalid sustained V2 policy format");
        cap = in.readInt();
        int trainingCps = in.readInt();
        depth = in.readInt();
        if (cap != 3 || trainingCps != 30 || depth != 10 || in.readInt() != CURRENT || in.readInt() != HISTORY)
            throw new IOException("Unsupported sustained V2 policy schema");
        clicks = new RollingClicks(roundCps);
        yaw = readBins(in, 1200);
        pitch = readBins(in, 600);
        sizes = new int[] {yaw.length, pitch.length, 3, 3, 2, 2, cap + 1, 2, 4};
        first = new Layer(in, CURRENT + HISTORY * depth, 72);
        second = new Layer(in, 72, 64);
        output = new Layer(in, 64, Arrays.stream(sizes).sum());
        int extension = in.read();
        if (extension == -1) {
            terrainRadius = -1;
            terrainWidth = localWidth = 0;
            multiscale = false;
            supportHidden = supportOutput = null;
            terrainHidden = terrainOutput = null;
        } else {
            if (extension != 'T' || in.readUnsignedByte() != 'R' || in.readUnsignedByte() != 'N') throw new IOException("Unknown sustained V2 policy extension");
            int version = in.readUnsignedByte();
            if (version != '1' && version != '2') throw new IOException("Unknown terrain version");
            multiscale = version == '2';
            terrainRadius = in.readInt();
            if (terrainRadius < 0 || terrainRadius > 8) throw new IOException("Invalid terrain radius");
            int side = 2 * terrainRadius + 1;
            if (multiscale && terrainRadius != 2) throw new IOException("Invalid multiscale radius");
            localWidth = 3 + 10 * side * side;
            terrainWidth = localWidth + (multiscale ? TerrainSupport.WIDTH : 0);
            terrainHidden = new Layer(in, localWidth, 32);
            terrainOutput = new Layer(in, 32, Arrays.stream(sizes).sum());
            supportHidden = multiscale ? new Layer(in, TerrainSupport.WIDTH, 32) : null;
            supportOutput = multiscale ? new Layer(in, 32, Arrays.stream(sizes).sum()) : null;
            if (in.read() != -1) throw new IOException("Trailing sustained V2 policy data");
        }
    }

    private static int[] readBins(DataInputStream in, int bound) throws IOException {
        int count = in.readInt();
        if (count < 1 || count > 64) throw new IOException("Invalid sustained V2 mouse bins");
        int[] result = new int[count];
        for (int i = 0; i < count; i++) {
            result[i] = in.readInt();
            if (Math.abs((long) result[i]) > bound || i > 0 && result[i] <= result[i - 1])
                throw new IOException("Invalid sustained V2 mouse bins");
        }
        return result;
    }

    void reset() {
        clicks.clear();
        resetHistory();
    }

    void resetHistory() {
        history.clear();
        features = null;
    }

    /** 'current' contains observable fields, including equipment. Fill pose and cadence here. */
    float[] observe(long stamp, double[] current, double[] pose) {
        now = stamp;
        remaining = clicks.remaining(now);
        current[58] = 1;
        current[59] = remaining;
        current[60] = clicks.refillSeconds(now);
        current[61] = clicks.limit;
        current[62] = cap;
        double dx = pose[0], dy = pose[1], dz = pose[2], angle = Math.toRadians(pose[9]);
        double sin = Math.sin(angle), cos = Math.cos(angle);
        double distance = Math.sqrt(dx * dx + dz * dz);
        double body = Math.toRadians(pose[10] - pose[9]), head = Math.toRadians(pose[11] - pose[9]);
        double[] spatial = {distance / 4, (dx * cos + dz * sin) / 4, dy / 2, (dz * cos - dx * sin) / 4,
                pose[3] * cos + pose[5] * sin, pose[4], pose[5] * cos - pose[3] * sin,
                pose[6] * cos + pose[8] * sin, pose[7], pose[8] * cos - pose[6] * sin,
                distance == 0 ? 0 : (-dx * cos - dz * sin) / distance,
                distance == 0 ? 1 : (dz * cos - dx * sin) / distance,
                Math.sin(body), Math.cos(body), Math.sin(head), Math.cos(head)};
        System.arraycopy(spatial, 0, current, 0, spatial.length);
        features = new float[CURRENT + HISTORY * depth];
        for (int i = 0; i < CURRENT; i++) features[i] = (float) current[i];
        int offset = CURRENT;
        for (History item : history) {
            features[offset++] = 1;
            features[offset++] = (float) ((now - item.stamp) / (double) SECOND);
            System.arraycopy(item.row, 0, features, offset, item.row.length);
            offset += item.row.length;
        }
        return features;
    }

    @FunctionalInterface
    interface VoxelSampler {
        // 0 = unknown, 1 = known air, 2 = known full cube.
        int sample(int x, int y, int z);
    }

    float[] terrainPatch(double x, double y, double z, VoxelSampler sampler) {
        int bx = (int) Math.floor(x), by = (int) Math.floor(y), bz = (int) Math.floor(z);
        float[] patch = new float[terrainWidth];
        patch[0] = (float) (x - bx);
        patch[1] = (float) (y - by);
        patch[2] = (float) (z - bz);
        int i = 3;
        for (int dy = -2; dy <= 2; dy++) {
            for (int dz = -terrainRadius; dz <= terrainRadius; dz++) {
                for (int dx = -terrainRadius; dx <= terrainRadius; dx++) {
                    int voxel = sampler.sample(bx + dx, by + dy, bz + dz);
                    patch[i++] = voxel == 0 ? 0 : 1;
                    patch[i++] = voxel == 2 ? 1 : 0;
                }
            }
        }
        return patch;
    }

    void encodeSupport(float[] patch, double x, double y, double z, double[] opponent,
                       TerrainSupport.Columns columns) {
        if (multiscale) TerrainSupport.encode(patch, localWidth, x, y, z, opponent, columns);
    }

    float[] withTerrain(float[] base, float[] patch) {
        if (patch.length != terrainWidth) throw new IllegalArgumentException("Incorrect terrain patch size");
        float[] values = Arrays.copyOf(base, base.length + patch.length);
        System.arraycopy(patch, 0, values, base.length, patch.length);
        return values;
    }

    float[] logits(float[] values) {
        float[] logits = output.apply(second.apply(first.apply(values, true), true), false);
        if (terrainWidth > 0) {
            int base = CURRENT + HISTORY * depth;
            if (values.length != base + terrainWidth) throw new IllegalArgumentException("Missing terrain patch");
            float[] residual = terrainOutput.apply(terrainHidden.apply(Arrays.copyOfRange(values, base, base + localWidth), true), false);
            if (multiscale) {
                float[] support = supportOutput.apply(supportHidden.apply(
                        Arrays.copyOfRange(values, base + localWidth, values.length), true), false);
                for (int i = 0; i < residual.length; i++) residual[i] += support[i];
            }
            for (int i = 0; i < logits.length; i++) logits[i] += residual[i];
        }
        int attack = 0;
        for (int h = 0; h < 6; h++) attack += sizes[h];
        for (int i = remaining + 1; i <= cap; i++) logits[attack + i] = -1e9f;
        return logits;
    }

    int[] choose(float[] logits, double[] draws) {
        int[] choices = new int[HEADS];
        int offset = 0;
        for (int h = 0; h < HEADS; h++) {
            int size = sizes[h], maximum = 0;
            for (int i = 1; i < size; i++) if (logits[offset + i] > logits[offset + maximum]) maximum = i;
            choices[h] = maximum;
            if (draws != null) {
                double[] weights = new double[size];
                double total = 0;
                for (int i = 0; i < size; i++)
                    total += weights[i] = Math.exp((double) logits[offset + i] - logits[offset + maximum]);
                double target = draws[h] * total;
                int j = 0;
                while (j < size - 1 && (target -= weights[j]) >= 0) j++;
                choices[h] = j;
            }
            offset += size;
        }
        return choices;
    }

    void remember(int[] choice, float beforePitch, float afterPitch) {
        clicks.spend(now, choice[6]);
        float[] row = new float[HISTORY - 2];
        int i = 0;
        for (int column : HISTORY_COLUMNS) row[i++] = features[column];
        row[i++] = yaw[choice[0]] / 1200f;
        row[i++] = (float) (((double) afterPitch - beforePitch) / 90.);
        row[i++] = choice[2] == 2 ? -1 : choice[2];
        row[i++] = choice[3] == 2 ? -1 : choice[3];
        row[i++] = choice[4];
        row[i++] = choice[5];
        row[i++] = choice[6];
        row[i++] = choice[7];
        row[i++] = choice[8] >= 2 ? 1 : 0;
        row[i] = choice[8] == 1 || choice[8] == 2 ? 1 : 0;
        history.addFirst(new History(now, row));
        if (history.size() > depth) history.removeLast();
    }
}
