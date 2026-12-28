package com.example;

import java.io.DataInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.Arrays;

/** Torch-free inference for a localhost round opponent. All quantities use client observations. */
final class TrainedPolicy {
    static final int HEADS = 7;
    final int[] yaw, pitch, sizes;
    final int features;
    private final double yawDivisor, pitchDivisor, pingDivisor;
    private final Layer first, second, actor;
    private final double[] temperatures;
    private double[] previous;
    private float[] last = new float[7], older = new float[7];

    private static final class Layer {
        final float[][] weight;
        final float[] bias;

        Layer(DataInputStream in, int inputs, int outputs) throws IOException {
            weight = new float[outputs][inputs];
            bias = new float[outputs];
            for (float[] row : weight) {
                for (int j = 0; j < inputs; j++) row[j] = in.readFloat();
            }
            for (int i = 0; i < outputs; i++) bias[i] = in.readFloat();
        }

        float[] apply(float[] input, boolean tanh) {
            float[] output = new float[bias.length];
            for (int i = 0; i < output.length; i++) {
                double sum = bias[i];
                for (int j = 0; j < input.length; j++) sum += (double) weight[i][j] * input[j];
                output[i] = tanh ? (float) Math.tanh((float) sum) : (float) sum;
            }
            return output;
        }
    }

    static TrainedPolicy load(InputStream stream) throws IOException {
        if (stream == null) throw new IOException("Policy missing from the local bot JAR. Deploy with --trained.");
        try (DataInputStream in = new DataInputStream(stream)) {
            return new TrainedPolicy(in);
        }
    }

    private TrainedPolicy(DataInputStream in) throws IOException {
        if (in.readInt() != 0x53425031) throw new IOException("Unrecognized policy format");
        features = in.readInt();
        int width1 = in.readInt(), width2 = in.readInt();
        if ((features != 38 && features != 40) || width1 < 1 || width1 > 512 || width2 < 1 || width2 > 512)
            throw new IOException("Unsupported feed-forward dimensions");
        yaw = bins(in);
        pitch = bins(in);
        yawDivisor = divisor(in);
        pitchDivisor = divisor(in);
        pingDivisor = divisor(in);
        sizes = new int[] {yaw.length, pitch.length, 3, 3, 2, 2, 2};
        temperatures = new double[HEADS];
        for (int i = 0; i < HEADS; i++) temperatures[i] = divisor(in);
        first = new Layer(in, features, width1);
        second = new Layer(in, width1, width2);
        actor = new Layer(in, width2, Arrays.stream(sizes).sum());
        if (in.read() != -1) throw new IOException("Unexpected trailing policy data");
    }

    private static double divisor(DataInputStream in) throws IOException {
        double value = in.readDouble();
        if (!Double.isFinite(value) || value <= 0) throw new IOException("Invalid policy scale");
        return value;
    }

    private static int[] bins(DataInputStream in) throws IOException {
        int count = in.readInt();
        if (count < 1 || count > 31) throw new IOException("Invalid mouse bin count");
        int[] result = new int[count];
        boolean zero = false;
        for (int i = 0; i < count; i++) {
            result[i] = in.readInt();
            if (Math.abs((long) result[i]) > 600 || (i > 0 && result[i] <= result[i - 1]))
                throw new IOException("Invalid mouse bins");
            zero |= result[i] == 0;
        }
        if (!zero) throw new IOException("Mouse bins must include zero");
        return result;
    }

    void reset() {
        previous = null;
        Arrays.fill(last, 0);
        Arrays.fill(older, 0);
    }

    // Own xyz, motion xyz, yaw, pitch, health, hurt, ground, sprint;
    // target xyz, yaw, hurt, ground, sprint; optional latency estimates (own, target).
    float[] encode(double[] a) {
        double dx = a[12] - a[0], dy = a[13] - a[1], dz = a[14] - a[2];
        double ddx = previous == null ? 0 : dx - previous[0];
        double ddy = previous == null ? 0 : dy - previous[1];
        double ddz = previous == null ? 0 : dz - previous[2];
        previous = new double[] {dx, dy, dz};
        double distance = Math.hypot(dx, dz), eye = a[1] + 1.62f;
        double aimY = Math.min(Math.max(eye, a[13] + .4), a[13] + 1.5);
        double yawError = Math.toDegrees(Math.atan2(-dx, dz)) - a[6] + 180;
        yawError -= Math.floor(yawError / 360) * 360 + 180;
        double pitchError = -Math.toDegrees(Math.atan2(aimY - eye, distance)) - a[7];
        double sin = Math.sin(Math.toRadians(a[6])), cos = Math.cos(Math.toRadians(a[6]));
        double orientation = Math.toRadians(a[15] - a[6]);
        double[] core = {distance / 4, Math.sin(Math.toRadians(yawError)), Math.cos(Math.toRadians(yawError)),
                pitchError / 45, (dx * cos + dz * sin) / 4, dy / 2, (dz * cos - dx * sin) / 4,
                a[3] * cos + a[5] * sin, a[4], a[5] * cos - a[3] * sin,
                ddx * cos + ddz * sin, ddy, ddz * cos - ddx * sin, a[8] / 20, a[9] / 10,
                a[10], a[11], a[7] / 90, a[16] / 10, a[17], a[18], Math.sin(orientation), Math.cos(orientation)};
        float[] encoded = new float[features];
        for (int i = 0; i < core.length; i++) encoded[i] = clip(core[i]);
        System.arraycopy(last, 0, encoded, 23, 7);
        System.arraycopy(older, 0, encoded, 30, 7);
        if (features == 40) {
            encoded[38] = clip(a[19] / pingDivisor);
            encoded[39] = clip(a[20] / pingDivisor);
        }
        return encoded;
    }

    private static float clip(double value) { return (float) Math.max(-2, Math.min(2, value)); }

    float[] logits(float[] input) {
        float[] output = actor.apply(second.apply(first.apply(input, true), true), false);
        int offset = 0;
        for (int i = 0; i < HEADS; i++) {
            float scale = (float) (1 / temperatures[i]);
            for (int j = 0; j < sizes[i]; j++) output[offset++] *= scale;
        }
        return output;
    }

    int[] choose(float[] logits, double[] draws) {
        int[] choices = new int[HEADS];
        for (int i = 0, offset = 0; i < HEADS; offset += sizes[i++]) {
            int maximum = 0;
            for (int j = 1; j < sizes[i]; j++)
                if (logits[offset + j] > logits[offset + maximum]) maximum = j;
            if (draws == null) {
                choices[i] = maximum;
                continue;
            }
            double total = 0;
            double[] weights = new double[sizes[i]];
            for (int j = 0; j < weights.length; j++)
                total += weights[j] = Math.exp((double) logits[offset + j] - logits[offset + maximum]);
            double remaining = draws[i] * total;
            int j = 0;
            while (j < weights.length - 1 && (remaining -= weights[j]) >= 0) j++;
            choices[i] = j;
        }
        return choices;
    }

    void remember(int[] a) {
        older = last;
        last = new float[] {clip(yaw[a[0]] / yawDivisor), clip(pitch[a[1]] / pitchDivisor),
                axis(a[2]), axis(a[3]), a[4], a[5], a[6]};
    }

    private static int axis(int a) { return a == 2 ? -1 : a; }
}
