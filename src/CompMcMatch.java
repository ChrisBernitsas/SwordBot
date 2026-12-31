package com.example;

import java.util.regex.Pattern;

/** Tracks the private match announced by CompMC in ordinary client chat. */
final class CompMcMatch {
    private static final long TRANSFER_NS = 45_000_000_000L;
    private static final long RESPAWN_NS = 3_000_000_000L;
    private static final String RANK = "(?:\\[[^]\\r\\n]+\\]\\s+)*";
    private static final String NAME = CompMcScope.TARGET;
    private static final Pattern ACCEPTED = Pattern.compile(
            "(?:" + RANK + NAME + " accepted! Starting duel on |Starting duel vs " + RANK + NAME + " on )[^:]+\\.\\.\\.");
    private static final Pattern OPPONENT = Pattern.compile("Opponent:\\s+" + RANK + NAME + "(?:\\s*\\(\\d+\\s*ms\\))?");
    private static final Pattern RESULT = Pattern.compile("(?:VICTORY|DEFEAT|DRAW|DUEL (?:ENDED|OVER)|MATCH (?:ENDED|OVER))[.!]?",
            Pattern.CASE_INSENSITIVE);
    private static final Pattern EXIT_COMMAND = Pattern.compile("/(?:lobby|hub|leave|spawn|l|play|queue)(?:\\s.*)?",
            Pattern.CASE_INSENSITIVE);

    private long acceptedAt = Long.MIN_VALUE;
    private Object world;
    private long lastDeath = Long.MIN_VALUE, generation;

    long generation() { return generation; }

    boolean recentDeath(long now) { return recent(lastDeath, now, RESPAWN_NS); }

    void receive(String message, long now, Object currentWorld, String localName) {
        for (String raw : message.split("\\R")) {
            String line = plain(raw);
            if (ACCEPTED.matcher(line).matches()) {
                clear();
                acceptedAt = now;
            } else if (RESULT.matcher(line).matches()) {
                clear();
            } else if (active(currentWorld) && localName != null && deathNotice(line, localName)) {
                lastDeath = now;
                generation++;
            } else if (line.startsWith("Opponent:") && recent(acceptedAt, now, TRANSFER_NS)) {
                boolean matched = OPPONENT.matcher(line).matches();
                clear();
                if (matched) world = currentWorld;
            }
        }
    }

    void receiveTitle(String title) {
        if (RESULT.matcher(plain(title)).matches()) clear();
    }

    private static String plain(String text) {
        return text.replaceAll("§.", "").trim();
    }

    boolean active(Object currentWorld) { return world != null && world == currentWorld; }

    void worldChanged(Object currentWorld) {
        if (world != null && !active(currentWorld)) clear();
    }

    void sentChat(String message) {
        if (EXIT_COMMAND.matcher(message.trim()).matches()) clear();
    }

    void clear() {
        if (world != null) generation++;
        acceptedAt = lastDeath = Long.MIN_VALUE;
        world = null;
    }

    private static boolean deathNotice(String line, String localName) {
        return line.equals(localName + " fell into the void.") || line.equals(NAME + " fell into the void.")
                || line.equals(localName + " was killed by " + NAME + ".")
                || line.equals(NAME + " was killed by " + localName + ".")
                || line.equals(localName + " was knocked into the void by " + NAME + ".")
                || line.equals(NAME + " was knocked into the void by " + localName + ".");
    }

    private static boolean recent(long stamp, long now, long window) {
        return stamp != Long.MIN_VALUE && now >= stamp && now - stamp <= window;
    }
}
