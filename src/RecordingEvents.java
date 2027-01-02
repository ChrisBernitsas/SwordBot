package com.example;

import java.io.IOException;
import java.io.Writer;
import java.util.concurrent.ConcurrentLinkedQueue;

/** Orders observations within a single recording. Each session has one writer. */
public final class RecordingEvents {
    private final ConcurrentLinkedQueue<String> rows = new ConcurrentLinkedQueue<>();
    private final long started = System.nanoTime();
    private long sequence;
    private boolean finished;
    private int pendingChars;
    private final int limit;

    public RecordingEvents() { this(Integer.MAX_VALUE); }

    RecordingEvents(int limit) { this.limit = limit; }

    synchronized boolean finishedAndEmpty() { return finished && rows.isEmpty(); }

    synchronized boolean finished() { return finished; }

    long elapsedAt(long stamp) {
        return stamp - started;
    }

    public synchronized void add(String type, String fields) {
        if (finished) return;
        if (pendingChars > limit - fields.length() - 256) {
            append("capture_gap", ",\"reason\":\"queue_limit\"");
            finish("queue_limit");
            return;
        }
        append(type, fields);
    }

    private void append(String type, String fields) {
        String row = "{\"type\":\"" + type + "\",\"seq\":" + sequence++
                + ",\"elapsed_ns\":" + elapsedAt(System.nanoTime())
                + ",\"ms\":" + System.currentTimeMillis() + fields + "}\n";
        rows.add(row);
        pendingChars += row.length();
    }

    public synchronized void finish(String reason) {
        if (finished) return;
        append("end", ",\"reason\":\"" + reason + "\"");
        finished = true;
    }

    public void drainTo(Writer out) throws IOException {
        String row;
        while ((row = poll()) != null) out.write(row);
    }

    private synchronized String poll() {
        String row = rows.poll();
        if (row != null) pendingChars -= row.length();
        return row;
    }
}
