package com.example;

public class BrainTest {
    static void check(boolean ok, String what) {
        if (!ok) throw new AssertionError(what);
        System.out.println("ok  " + what);
    }
    public static void main(String[] args) {
        // Aim converges from any starting direction, on every level
        for (int l = 0; l < 4; l++) {
            int worst = 0;
            for (int ang = 0; ang < 360; ang += 15) {
                BotBrain b = new BotBrain(ang); b.setLevel(l);
                BotBrain.View v = new BotBrain.View();
                v.tx = 2.5 * Math.cos(Math.toRadians(ang)); v.tz = 2.5 * Math.sin(Math.toRadians(ang));
                int t = 0;
                for (; t < 100; t++) {
                    v.lookYaw = v.yaw;
                    BotBrain.Action a = b.tick(v);
                    v.yaw += a.yawDelta; v.pitch += a.pitchDelta;
                    if (a.attack) break;
                }
                worst = Math.max(worst, t);
            }
            check(worst < 100, BotBrain.LEVELS[l].name + " lands a click from any angle, worst tick " + worst);
        }
        BotBrain b = new BotBrain(1); b.setLevel(3);
        BotBrain.View v = new BotBrain.View(); v.tz = 3.6;
        check(!b.tick(v).attack, "no click out of reach");
        v.tz = 2.5; v.targetHurtTime = 8;
        check(!b.tick(v).attack, "no click while target is immune");
        v.targetHurtTime = 0;
        BotBrain.Action a = b.tick(v);
        check(a.attack && !a.forward && a.sprint, "hit releases W for that tick");
        a = b.tick(v);
        check(!a.attack && a.forward, "W pressed again and no click on the next tick");
        v.hurtTime = 10; v.onGround = true;
        check(b.tick(v).jump, "jump reset on the hit tick");
        v.hurtTime = 9;
        check(!b.tick(v).jump, "no jump afterwards");
        v.tz = 2.5; v.hurtTime = 8; v.targetHurtTime = 9; v.lookYaw = 90;
        BotBrain.applyFixedRule(v, a, 0, 0);
        check(a.attack && a.forward && a.jump, "fixed rule uses body aim, holds W and jumps from visible hurt");
        BotBrain.applyFixedRule(v, a, 20, 0);
        check(!a.attack, "fixed rule withholds tap when body ray misses");
        check(Math.abs(BotBrain.wrap(350) + 10) < 1e-4, "angle wrapping");
    }
}
