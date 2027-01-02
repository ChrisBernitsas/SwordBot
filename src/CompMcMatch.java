package com.example;

import java.util.regex.Pattern;

/** Tracks the private match announced by CompMC in ordinary client chat. */
final class CompMcMatch {
    private static final long TRANSFER_NS = 45_000_000_000L;
    private static final long RESPAWN_NS = 3_000_000_000L;
    private static final String RANK = "(?:\\[[^]\\r\\n]+\\]\\s+)*";
    private static final Pattern RESULT = Pattern.compile("(?:VICTORY|DEFEAT|DRAW|DUEL (?:ENDED|OVER)|MATCH (?:ENDED|OVER))[.!]?",
            Pattern.CASE_INSENSITIVE);
    private static final Pattern EXIT_COMMAND = Pattern.compile("/(?:lobby|hub|leave|spawn|l|play|queue)(?:\\s.*)?",
            Pattern.CASE_INSENSITIVE);

    private long acceptedAt = Long.MIN_VALUE;
    private Object world;
    private long lastDeath = Long.MIN_VALUE, generation;
    private String opponent;
    private String observedOutcome;
    private Pattern accepted, announcedOpponent;

    CompMcMatch() { select(CompMcScope.TARGET); }

    void select(String name) {
        if (name.equalsIgnoreCase(opponent)) return;
        clear();
        opponent = name;
        String exactName = "(?i:" + Pattern.quote(name) + ")";
        accepted = Pattern.compile(
                "(?:" + RANK + exactName + " accepted! Starting duel on |Starting duel vs "
                + RANK + exactName + " on )[^:]+\\.\\.\\.");
        announcedOpponent = Pattern.compile("Opponent:\\s+" + RANK + exactName + "(?:\\s*\\(\\d+\\s*ms\\))?");
    }

    String outcome() { return observedOutcome; }

    private void result(String announcement) {
        clear();
        String upper = announcement.toUpperCase(java.util.Locale.ROOT);
        if (upper.startsWith("VICTORY")) observedOutcome = "win";
        else if (upper.startsWith("DEFEAT")) observedOutcome = "loss";
        else if (upper.startsWith("DRAW")) observedOutcome = "draw";
    }

    long generation() { return generation; }

    boolean recentDeath(long now) { return recent(lastDeath, now, RESPAWN_NS); }

    void receive(String message, long now, Object currentWorld, String localName) {
        for (String raw : message.split("\\R")) {
            String line = plain(raw);
            if (accepted.matcher(line).matches()) {
                clear();
                acceptedAt = now;
            } else if (RESULT.matcher(line).matches()) {
                if (active(currentWorld)) result(line);
                else clear();
            } else if (active(currentWorld) && localName != null && deathNotice(line, localName)) {
                lastDeath = now;
                observedOutcome = line.regionMatches(true, 0, localName + " ", 0, localName.length() + 1)
                        ? "loss" : "win";
                generation++;
            } else if (line.startsWith("Opponent:") && recent(acceptedAt, now, TRANSFER_NS)) {
                boolean matched = announcedOpponent.matcher(line).matches();
                clear();
                if (matched) world = currentWorld;
            }
        }
    }

    void receiveTitle(String title) {
        String line = plain(title);
        if (RESULT.matcher(line).matches()) {
            if (world != null) result(line);
            else clear();
        }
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
        observedOutcome = null;
    }

    private boolean deathNotice(String line, String localName) {
        return line.equalsIgnoreCase(localName + " fell into the void.")
                || line.equalsIgnoreCase(opponent + " fell into the void.")
                || line.equalsIgnoreCase(localName + " was killed by " + opponent + ".")
                || line.equalsIgnoreCase(opponent + " was killed by " + localName + ".")
                || line.equalsIgnoreCase(localName + " was knocked into the void by " + opponent + ".")
                || line.equalsIgnoreCase(opponent + " was knocked into the void by " + localName + ".");
    }

    private static boolean recent(long stamp, long now, long window) {
        return stamp != Long.MIN_VALUE && now >= stamp && now - stamp <= window;
    }
}
