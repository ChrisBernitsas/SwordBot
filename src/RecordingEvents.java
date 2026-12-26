package com.example;

import java.io.IOException;
import java.io.Writer;
import java.util.concurrent.ConcurrentLinkedQueue;

/** Orders client observations and packet observations within a single recording. */
final class RecordingEvents {
    private final ConcurrentLinkedQueue<String> rows = new ConcurrentLinkedQueue<>();
    private final long started = System.nanoTime();
    private long sequence;
    private boolean finished;

    synchronized void add(String type, String fields) {
        if (finished) return;
        rows.add("{\"type\":\"" + type + "\",\"seq\":" + sequence++
                + ",\"elapsed_ns\":" + (System.nanoTime() - started)
                + ",\"ms\":" + System.currentTimeMillis() + fields + "}\n");
    }

    synchronized void finish(String reason) {
        add("end", ",\"reason\":\"" + reason + "\"");
        finished = true;
    }

    // Only the client thread drains and writes rows.
    void drainTo(Writer out) throws IOException {
        String row;
        while ((row = rows.poll()) != null) out.write(row);
    }
}
