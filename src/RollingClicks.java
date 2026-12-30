package com.example;

import java.util.ArrayDeque;
import java.util.Deque;

/** Attack presses queued by the bot in the last second of client time. */
final class RollingClicks {
    static final long SECOND = 1_000_000_000L;
    private final Deque<Long> stamps = new ArrayDeque<>();
    final int limit;

    RollingClicks(int limit) {
        if (limit < 1 || limit > 30) throw new IllegalArgumentException("Invalid bot CPS limit");
        this.limit = limit;
    }

    int remaining(long now) {
        while (!stamps.isEmpty() && now - stamps.peekFirst() >= SECOND) stamps.removeFirst();
        return limit - stamps.size();
    }

    double refillSeconds(long now) {
        return stamps.isEmpty() ? 0 : (SECOND - (now - stamps.peekFirst())) / (double) SECOND;
    }

    void spend(long now, int count) {
        if (count < 0 || count > 3 || count > remaining(now)) {
            throw new IllegalStateException("Bot attack exceeds click budget");
        }
        for (int i = 0; i < count; i++) stamps.addLast(now);
    }

    void clear() {
        stamps.clear();
    }
}
