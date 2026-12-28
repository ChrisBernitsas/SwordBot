package com.example;

import java.io.BufferedReader;
import java.io.FileInputStream;
import java.io.InputStreamReader;
import java.util.Arrays;

/** Runs the very same encoder, history, inference and sampler used by the client. */
public final class TrainedPolicyReplay {
    public static void main(String[] args) throws Exception {
        TrainedPolicy policy = TrainedPolicy.load(new FileInputStream(args[0]));
        BufferedReader input = new BufferedReader(new InputStreamReader(System.in));
        for (String line; (line = input.readLine()) != null; ) {
            if ("reset".equals(line)) {
                policy.reset();
                continue;
            }
            double[] row = Arrays.stream(line.split(" ")).mapToDouble(Double::parseDouble).toArray();
            int n = policy.features == 40 ? 21 : 19;
            float[] encoded = policy.encode(Arrays.copyOf(row, n));
            float[] logits = policy.logits(encoded);
            int[] choices = policy.choose(logits, row.length == n ? null : Arrays.copyOfRange(row, n, row.length));
            policy.remember(choices);
            System.out.println(Arrays.toString(encoded) + "|" + Arrays.toString(logits) + "|" + Arrays.toString(choices));
        }
    }
}
