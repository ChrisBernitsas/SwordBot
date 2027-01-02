package com.example;

import java.io.DataInputStream;
import java.io.DataOutputStream;

/** Sparse loaded-map fixture, including unloaded columns and changes between rows. */
public final class TerrainSupportFixture {
    public static void main(String[] args) throws Exception {
        DataInputStream input = new DataInputStream(System.in);
        DataOutputStream output = new DataOutputStream(System.out);
        int rows = input.readInt();
        for (int i = 0; i < rows; i++) {
            double x = input.readDouble(), y = input.readDouble(), z = input.readDouble();
            double[] remote = input.readBoolean()
                    ? new double[] {input.readDouble(), input.readDouble(), input.readDouble()} : null;
            int boundary = input.readInt(), raised = input.readInt();
            float[] features = new float[TerrainSupport.WIDTH];
            TerrainSupport.encode(features, 0, x, y, z, remote, (cx, cz, min, max) -> {
                if (cx < boundary) return TerrainSupport.UNKNOWN;
                if (cx >= 12 || cz >= 50 || cz < -50) return min;
                int top = cx >= 2 && cx < 6 && cz >= -5 && cz < 0 ? raised : 4;
                return Math.max(min, Math.min(top, max + 1));
            });
            for (float value : features) output.writeFloat(value);
        }
        output.flush();
    }
}
