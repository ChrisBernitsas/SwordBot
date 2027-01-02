package com.example;

import java.io.BufferedWriter;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.OutputStreamWriter;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.util.zip.GZIPOutputStream;

/** A single background writer owns the gzip stream and publishes it only after close. */
final class CompressedRecording {
    private final RecordingEvents events;
    private final File partial;
    final File file;
    private final Thread shutdown;
    private volatile boolean done;
    volatile String failure;

    CompressedRecording(File directory, RecordingEvents events) throws IOException {
        this.events = events;
        partial = File.createTempFile(System.currentTimeMillis() + "-", ".jsonl.gz.partial", directory);
        file = new File(directory, partial.getName().substring(0, partial.getName().length() - ".partial".length()));
        Thread writer = new Thread(this::write, "SwordBot recording writer");
        writer.setDaemon(true);
        shutdown = new Thread(() -> {
            events.finish("client_shutdown");
            try { writer.join(3000); }
            catch (InterruptedException e) { Thread.currentThread().interrupt(); }
        }, "SwordBot recording shutdown");
        Runtime.getRuntime().addShutdownHook(shutdown);
        writer.start();
    }

    boolean done() { return done; }

    private void write() {
        try {
            try (BufferedWriter out = new BufferedWriter(new OutputStreamWriter(new GZIPOutputStream(
                    new FileOutputStream(partial), 65536, true), StandardCharsets.UTF_8), 65536)) {
                long lastFlush = System.nanoTime();
                for (;;) {
                    events.drainTo(out);
                    if (events.finishedAndEmpty()) break;
                    long now = System.nanoTime();
                    if (now - lastFlush >= 1_000_000_000L) {
                        out.flush();
                        if (partial.length() >= 256L * 1024 * 1024) events.finish("size_limit");
                        lastFlush = now;
                    }
                    Thread.sleep(10);
                }
            }
            Files.move(partial.toPath(), file.toPath(), StandardCopyOption.ATOMIC_MOVE);
        } catch (IOException | InterruptedException error) {
            failure = error.toString();
            events.finish("write_error");
        } finally {
            done = true;
            try { Runtime.getRuntime().removeShutdownHook(shutdown); }
            catch (IllegalStateException ignored) { /* JVM shutdown is in progress. */ }
        }
    }
}
