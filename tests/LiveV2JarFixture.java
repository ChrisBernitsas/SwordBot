package com.example;

import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.FileInputStream;
import java.io.InputStream;

/** Replay timestamped observations through either deployed V2 ABI. */
public final class LiveV2JarFixture {
    public static void main(String[] args) throws Exception {
        try (DataInputStream in = new DataInputStream(System.in);
             DataOutputStream out = new DataOutputStream(System.out);
             InputStream weights = new FileInputStream(args[0])) {
            int limit = Integer.parseInt(args[1]);
            V2Policy policy;
            if (args.length == 3) {
                if (limit != 30) throw new IllegalArgumentException("Legacy V2 only supports 30 CPS");
                policy = (V2Policy) V2Policy.class.getDeclaredMethod("load", InputStream.class)
                        .invoke(null, weights);
            } else {
                policy = V2Policy.load(weights, limit);
            }
            int count = in.readInt();
            for (int i = 0; i < count; i++) {
                if (in.readBoolean()) policy.reset();
                long now = in.readLong();
                double[] current = new double[V2Policy.CURRENT];
                for (int j = 0; j < current.length; j++) current[j] = in.readDouble();
                // Recover a yaw-zero pose from the recorded relative spatial coordinates.
                double[] pose = {current[1] * 4, current[2] * 2, current[3] * 4,
                        current[4], current[5], current[6], current[7], current[8], current[9], 0,
                        Math.toDegrees(Math.atan2(current[12], current[13])),
                        Math.toDegrees(Math.atan2(current[14], current[15]))};
                double[] draws = null;
                if (in.readBoolean()) {
                    draws = new double[V2Policy.HEADS];
                    for (int j = 0; j < draws.length; j++) draws[j] = in.readDouble();
                }
                float before = (float) (current[18] * 90);
                float[] features = policy.observe(now, current, pose);
                float[] logits = policy.logits(features);
                int[] choices = policy.choose(logits, draws);
                float after = Math.max(-90, Math.min(90, (float) (before + policy.pitch[choices[1]] * .15)));
                policy.remember(choices, before, after);
                for (float value : features) out.writeFloat(value);
                for (float value : logits) out.writeFloat(value);
                for (int choice : choices) out.writeInt(choice);
            }
        }
    }
}
