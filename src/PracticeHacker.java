package com.example;

import java.util.Random;

/** Adapted from robbiebusinessacc/rl-mc-pvp-bot PracticeHacker, MIT. See bundled license. */
final class PracticeHacker {
    private static final int[] CAMERA_BINS = {-30, -15, -7, -3, -1, 0, 1, 3, 7, 15, 30};
    private final Random rng;
    private int cooldown, strafeDir, strafeTicks, hopTicks, critPhase, tapPhase, previousHurt;

    PracticeHacker(long seed) {
        rng = new Random(seed);
        reset();
    }

    void reset() {
        cooldown = critPhase = tapPhase = previousHurt = 0;
        switchStrafe();
        hopTicks = 20 + rng.nextInt(40);
    }

    private void switchStrafe() {
        strafeDir = rng.nextBoolean() ? 1 : -1;
        strafeTicks = 10 + rng.nextInt(40);
    }

    private static int camera(double error) {
        int best = CAMERA_BINS[0];
        for (int bin : CAMERA_BINS) {
            if (Math.abs(error - bin) < Math.abs(error - best)) best = bin;
        }
        return best;
    }

    BotBrain.Action tick(BotBrain.View view) {
        double dx = view.tx - view.x, dy = view.ty - view.y, dz = view.tz - view.z;
        double distance = Math.sqrt(dx * dx + dy * dy + dz * dz);
        double yaw = Math.toDegrees(Math.atan2(-dx, dz)) - view.yaw;
        yaw -= 360 * Math.floor((yaw + 180) / 360);
        double pitch = -Math.toDegrees(Math.atan2(dy + .9 - view.eyeHeight, Math.hypot(dx, dz))) - view.pitch;
        double noise = 1.5 * rng.nextGaussian();
        BotBrain.Action action = new BotBrain.Action();
        action.yawDelta = camera(yaw + noise);
        action.pitchDelta = camera(pitch + .5 * noise);
        action.forward = distance > 2.8;
        action.back = distance < 2;
        action.sprint = distance > 3.2;
        if (--strafeTicks <= 0) switchStrafe();
        action.left = distance < 3.2 && strafeDir < 0;
        action.right = distance < 3.2 && strafeDir > 0;

        boolean hop = --hopTicks <= 0 && view.onGround;
        if (hop) hopTicks = 20 + rng.nextInt(40);
        if (view.onGround && distance > 1.8 && distance < 2.8 && view.targetHurtTime == 0
                && critPhase == 0 && rng.nextDouble() < .04) critPhase = 9;
        boolean inCrit = critPhase > 0;
        action.jump = inCrit ? critPhase == 9 : hop;
        if (inCrit) critPhase--;

        cooldown = Math.max(cooldown - 1, 0);
        double aimDistance = Math.max(distance, .5);
        boolean aimed = Math.abs(yaw) < Math.toDegrees(Math.atan2(.35, aimDistance))
                && Math.abs(pitch) < Math.toDegrees(Math.atan2(1.05, aimDistance));
        boolean critWindow = inCrit && critPhase <= 4 && !view.onGround;
        action.attack = cooldown == 0 && distance < 3.05 && aimed && (view.targetHurtTime == 0 || critWindow);
        if (action.attack) cooldown = 2;

        if (view.targetHurtTime > previousHurt) tapPhase = 2;
        previousHurt = view.targetHurtTime;
        if (tapPhase == 2) action.forward = action.back = false;
        if (tapPhase == 1) {
            action.forward = action.sprint = true;
            action.back = false;
        }
        if (tapPhase > 0) tapPhase--;
        return action;
    }
}
