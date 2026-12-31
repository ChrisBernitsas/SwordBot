package com.example;

import java.util.Locale;

/** Explicit scope of the current private-duel authorization. */
final class CompMcScope {
    static final String TARGET = "KDK0";
    static final String HOST = "compmc.net";

    static boolean server(String address) {
        if (address == null) return false;
        String value = address.trim().toLowerCase(Locale.ROOT);
        return HOST.equals(value) || (HOST + ":25565").equals(value);
    }
}
