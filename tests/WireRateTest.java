package com.example;

public final class WireRateTest {
    public static void main(String[] args) {
        WireRate rate = new WireRate();
        check(rate.count(10), 0);
        check(rate.recent(10, 100) ? 1 : 0, 0);
        rate.mark(50);
        rate.mark(60);
        check(rate.count(59), 1);
        check(rate.count(60), 2);
        check(rate.recent(59, 100) ? 1 : 0, 0);
        check(rate.recent(159, 100) ? 1 : 0, 1);
        check(rate.recent(160, 100) ? 1 : 0, 0);
        check(rate.count(1_000_000_050L), 1);
        check(rate.count(1_000_000_060L), 0);
        WireRate button = new WireRate();
        button.mark(1);
        check(button.count(900_000_001L), 1);   // Held without additional presses.
        check(button.count(1_000_000_001L), 0);
        for (int i = 0; i < 10; i++) button.mark(2_000_000_000L + i * 35_000_000L);
        check(button.count(2_400_000_000L), 10);
        for (int i = 0; i < 200; i++) rate.mark(2_000_000_000L + i);
        check(rate.count(2_000_000_200L), 128);
        System.out.println("ok  HUD rolling wire CPS window, finite storage and timestamp boundary");
    }

    private static void check(int observed, int expected) {
        if (observed != expected) throw new AssertionError(observed + " != " + expected);
    }
}
