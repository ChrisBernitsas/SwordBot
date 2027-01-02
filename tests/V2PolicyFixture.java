package com.example;

import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.FileInputStream;

public final class V2PolicyFixture {
    public static void main(String[] args) throws Exception {
        V2Policy policy = V2Policy.load(new FileInputStream(args[0]), Integer.parseInt(args[2]));
        DataOutputStream out = new DataOutputStream(System.out);
        try (DataInputStream data = new DataInputStream(new FileInputStream(args[1]))) {
            int rows = data.readInt();
            for (int row = 0; row < rows; row++) {
                if (data.readBoolean()) policy.reset();
                long stamp = data.readLong();
                double[] current = new double[V2Policy.CURRENT], pose = new double[12], draws = new double[V2Policy.HEADS];
                for (int i = 0; i < current.length; i++) current[i] = data.readDouble();
                for (int i = 0; i < pose.length; i++) pose[i] = data.readDouble();
                for (int i = 0; i < draws.length; i++) draws[i] = data.readDouble();
                float before = data.readFloat(), after = data.readFloat();
                float[] encoded = policy.observe(stamp, current, pose);
                if (policy.terrainWidth > 0) {
                    double x = data.readDouble(), y = data.readDouble(), z = data.readDouble();
                    int radius = policy.terrainRadius, width = 2 * radius + 1;
                    int bx = (int) Math.floor(x), by = (int) Math.floor(y), bz = (int) Math.floor(z);
                    byte[] world = new byte[5 * width * width];
                    data.readFully(world);
                    float[] voxels = policy.terrainPatch(x, y, z, (cx, cy, cz) ->
                            world[((cx - bx + radius) * width + cz - bz + radius) * 5 + cy - by + 2]);
                    if (policy.multiscale) {
                        double[] remote = {data.readDouble(), data.readDouble(), data.readDouble()};
                        int[][] boxes = new int[data.readInt()][6];
                        for (int[] box : boxes)
                            for (int i = 0; i < box.length; i++) box[i] = data.readInt();
                        policy.encodeSupport(voxels, x, y, z, remote, (cx, cz, minY, maxY) -> {
                            int highest = minY;
                            for (int cy = minY; cy <= maxY; cy++)
                                for (int[] box : boxes)
                                    if (box[0] <= cx && cx < box[3] && box[1] <= cy
                                            && cy < box[4] && box[2] <= cz && cz < box[5]) highest = cy+1;
                            return highest;
                        });
                    }
                    encoded = policy.withTerrain(encoded, voxels);
                }
                float[] logits = policy.logits(encoded);
                int[] choices = policy.choose(logits, row % 2 == 0 ? draws : null);
                policy.remember(choices, before, after);
                for (float item : encoded) out.writeFloat(item);
                for (float item : logits) out.writeFloat(item);
                for (int choice : choices) out.writeInt(choice);
            }
        }
        out.flush();
    }
}
