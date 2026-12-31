package com.example;

import java.util.Locale;
import java.util.function.Function;

/** Explicit scope of the current private-duel authorization. */
final class CompMcScope {
    static final String TARGET = "KDK0";
    static final String HOST = "compmc.net";
    static final int ARM_RANGE = 100;

    static boolean withinArmRange(double distanceSquared) {
        return distanceSquared >= 0 && distanceSquared <= ARM_RANGE * ARM_RANGE;
    }

    static boolean mayAttack(boolean entityPick, Object picked, Object target) {
        return entityPick && target != null && picked == target;
    }

    static boolean server(String address) {
        if (address == null) return false;
        String value = address.trim().toLowerCase(Locale.ROOT);
        return HOST.equals(value) || (HOST + ":25565").equals(value);
    }

    static <T> T findOpponent(Iterable<T> players, T own, Function<T, String> name) {
        T found = null;
        for (T player : players) {
            if (player == own || !TARGET.equalsIgnoreCase(name.apply(player))) continue;
            if (found != null) throw new IllegalStateException("More than one entity matches " + TARGET + ".");
            found = player;
        }
        if (found == null) throw new IllegalStateException(TARGET + " is not loaded in your current world.");
        return found;
    }
}
