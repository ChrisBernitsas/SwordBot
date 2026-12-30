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

    long elapsedAt(long stamp) {
        return stamp - started;
    }

    public synchronized void add(String type, String fields) {
        if (finished) return;
        rows.add("{\"type\":\"" + type + "\",\"seq\":" + sequence++
                + ",\"elapsed_ns\":" + elapsedAt(System.nanoTime())
                + ",\"ms\":" + System.currentTimeMillis() + fields + "}\n");
    }

    public synchronized void finish(String reason) {
        add("end", ",\"reason\":\"" + reason + "\"");
        finished = true;
    }

    public void drainTo(Writer out) throws IOException {
        String row;
        while ((row = rows.poll()) != null) out.write(row);
    }
}
