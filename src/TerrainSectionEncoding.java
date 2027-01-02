package com.example;

import java.util.Base64;

/** Bedwars Bot section wire layout: x fastest, then z, then y. */
final class TerrainSectionEncoding {
    static String fields(char[] states) {
        if (states != null && states.length != 4096) throw new IllegalArgumentException("section size");
        int first = states == null ? 0 : states[0];
        int nonAir = 0;
        boolean uniform = true;
        if (states != null) for (char value : states) {
            if (value != 0) nonAir++;
            if (value != first) uniform = false;
        }
        String metrics = ",\"coverage_blocks\":4096,\"non_air_blocks\":" + nonAir;
        if (uniform) return metrics + ",\"state_encoding\":\"uniform_u16_v1\",\"state_data\":\"" + first + "\"";
        byte[] bytes = new byte[8192];
        for (int i = 0; i < states.length; i++) {
            bytes[2 * i] = (byte) states[i];
            bytes[2 * i + 1] = (byte) (states[i] >>> 8);
        }
        return metrics + ",\"state_encoding\":\"u16le_base64_v1\",\"state_layout\":\"local_y_z_x\""
                + ",\"state_byte_order\":\"little_endian\",\"state_data\":\""
                + Base64.getEncoder().encodeToString(bytes) + "\"";
    }
}
