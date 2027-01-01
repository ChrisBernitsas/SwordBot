package com.example;

import java.util.Locale;
import java.util.function.Function;
import java.util.regex.Pattern;

/** Host, player name and entity boundaries for private duels. */
final class CompMcScope {
    static final String TARGET = "KDK0";
    static final String HOST = "compmc.net";
    static final int ARM_RANGE = 100;
    private static final Pattern USERNAME = Pattern.compile("[A-Za-z0-9_]{1,16}");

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

    static String targetName(String requested) {
        String normalized = requested.trim();
        if (normalized.isEmpty()) return normalized;
        if (TARGET.equalsIgnoreCase(normalized)) return TARGET;
        if (!USERNAME.matcher(normalized).matches())
            throw new IllegalArgumentException("Enter a Minecraft username (letters, numbers or underscore).");
        return normalized;
    }

    static <T> T findOpponent(Iterable<T> players, T own, Function<T, String> name, String target) {
        if (!USERNAME.matcher(target).matches()) throw new IllegalArgumentException("Invalid private-duel target.");
        T found = null;
        for (T player : players) {
            if (player == own || !target.equalsIgnoreCase(name.apply(player))) continue;
            if (found != null) throw new IllegalStateException("More than one entity matches " + target + ".");
            found = player;
        }
        if (found == null) throw new IllegalStateException(target + " is not loaded in your current world.");
        return found;
    }
}
