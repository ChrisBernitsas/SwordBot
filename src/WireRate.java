package com.example;

/** Fixed-size trailing-second meter. Network writes and client samples can run on different threads. */
final class WireRate {
    private final long[] times = new long[128];
    private int next, size;

    synchronized void mark(long now) {
        times[next] = now;
        next = (next + 1) % times.length;
        size = Math.min(size + 1, times.length);
    }

    synchronized boolean recent(long now, long duration) {
        if (size == 0) return false;
        long age = now - times[(next + times.length - 1) % times.length];
        return age >= 0 && age < duration;
    }

    synchronized int count(long now) {
        int current = 0;
        for (int i = 0; i < size; i++) {
            long age = now - times[i];
            if (age >= 0 && age < 1_000_000_000L) current++;
        }
        return current;
    }
}
