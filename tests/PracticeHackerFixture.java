package com.example;

import java.util.Locale;
import java.util.Scanner;

/** Reads the same view timeline as the Python parity test. */
public class PracticeHackerFixture {
    public static void main(String[] args) {
        Scanner input = new Scanner(System.in).useLocale(Locale.ROOT);
        PracticeHacker opponent = new PracticeHacker(421);
        while (input.hasNextDouble()) {
            BotBrain.View view = new BotBrain.View();
            view.tx = input.nextDouble();
            view.ty = input.nextDouble();
            view.tz = input.nextDouble();
            view.yaw = input.nextFloat();
            view.pitch = input.nextFloat();
            view.targetHurtTime = input.nextInt();
            view.onGround = input.nextInt() == 1;
            BotBrain.Action a = opponent.tick(view);
            System.out.printf(Locale.ROOT, "%.6f %.6f %b %b %b %b %b %b %b%n",
                    view.yaw + Math.round(a.yawDelta / .15f) * .15f,
                    view.pitch - Math.round(-a.pitchDelta / .15f) * .15f,
                    a.forward, a.back, a.left, a.right, a.jump, a.sprint, a.attack);
        }
    }
}
