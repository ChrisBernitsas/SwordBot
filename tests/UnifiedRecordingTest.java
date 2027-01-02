package com.example;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.Base64;
import java.util.zip.GZIPInputStream;

public final class UnifiedRecordingTest {
    public static void main(String[] args) throws Exception {
        char[] section = new char[4096];
        if (!TerrainSectionEncoding.fields(section).equals(TerrainSectionEncoding.fields(null)))
            throw new AssertionError("empty and absent sections represent the same air");
        section[1] = 0xa235;
        String fields = TerrainSectionEncoding.fields(section);
        String prefix = "\"state_data\":\"";
        byte[] bytes = Base64.getDecoder().decode(fields.substring(fields.indexOf(prefix) + prefix.length(),
                fields.length() - 1));
        if (bytes.length != 8192 || (bytes[2] & 255) != 0x35 || (bytes[3] & 255) != 0xa2)
            throw new AssertionError("incorrect little-endian section data");

        File dir = Files.createTempDirectory("swordbot-gzip-test").toFile();
        RecordingEvents events = new RecordingEvents(1024);
        events.add("start", ",\"schema\":3");
        CompressedRecording archive = new CompressedRecording(dir, events);
        events.add("overflow", new String(new char[1024]));
        events.finish("manual");
        events.add("late", "");
        long deadline = System.nanoTime() + 3_000_000_000L;
        while (!archive.done() && System.nanoTime() < deadline) Thread.sleep(10);
        if (!archive.done() || archive.failure != null || !archive.file.isFile())
            throw new AssertionError("recording failed to publish: " + archive.failure);
        try (InputStream in = new GZIPInputStream(Files.newInputStream(archive.file.toPath()))) {
            ByteArrayOutputStream buffer = new ByteArrayOutputStream();
            byte[] block = new byte[1024];
            for (int read; (read = in.read(block)) != -1;) buffer.write(block, 0, read);
            String rows = new String(buffer.toByteArray(), StandardCharsets.UTF_8);
            if (!rows.contains("\"type\":\"capture_gap\"") || !rows.contains("\"type\":\"end\"")
                    || !rows.contains("\"reason\":\"queue_limit\"") || rows.contains("\"type\":\"late\"")
                    || rows.split("\n").length != 3)
                throw new AssertionError(rows);
        } finally {
            Files.delete(archive.file.toPath());
            Files.delete(dir.toPath());
        }
        System.out.println("ok  Bedwars terrain byte order, bounded capture gap and gzip footer");
    }
}
