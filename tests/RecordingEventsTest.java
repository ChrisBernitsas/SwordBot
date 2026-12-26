package com.example;

import java.io.StringWriter;
import java.util.concurrent.CountDownLatch;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

public class RecordingEventsTest {
    public static void main(String[] args) throws Exception {
        RecordingEvents events = new RecordingEvents();
        events.add("start", "");
        CountDownLatch firstPacket = new CountDownLatch(1);
        CountDownLatch firstBatch = new CountDownLatch(1);
        StringWriter out = new StringWriter();
        Thread network = new Thread(() -> {
            events.add("velocity", "");
            firstPacket.countDown();
            for (int i = 0; i < 2000; i++) {
                events.add("velocity", "");
                if (i == 999) firstBatch.countDown();
            }
        });
        network.start();
        firstPacket.await();
        for (int i = 0; i < 1000; i++) {
            events.add("tick", "");
            events.drainTo(out);
        }
        firstBatch.await();
        events.finish("manual");
        network.join();
        events.add("late_packet", "");
        events.drainTo(out);

        String[] rows = out.toString().split("\n");
        Pattern stamp = Pattern.compile("\"seq\":(\\d+),\"elapsed_ns\":(\\d+),\"ms\":(\\d+)");
        long previous = -1;
        int ticks = 0;
        int packets = 0;
        for (int i = 0; i < rows.length; i++) {
            Matcher matcher = stamp.matcher(rows[i]);
            if (!matcher.find() || Long.parseLong(matcher.group(1)) != i) {
                throw new AssertionError("missing or out-of-order row " + i);
            }
            long elapsed = Long.parseLong(matcher.group(2));
            if (elapsed < previous) throw new AssertionError("elapsed time reversed at row " + i);
            previous = elapsed;
            if (rows[i].contains("\"type\":\"tick\"")) ticks++;
            if (rows[i].contains("\"type\":\"velocity\"")) packets++;
        }
        if (ticks != 1000 || packets < 1001 || packets > 2001
                || !rows[0].contains("\"type\":\"start\"")
                || !rows[rows.length - 1].contains("\"type\":\"end\"")) {
            throw new AssertionError("recording lifecycle or concurrent drain lost rows");
        }
        System.out.println("ok  concurrent recording order, elapsed time, and session close");
    }
}
