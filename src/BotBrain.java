package com.example;

import java.util.ArrayDeque;
import java.util.Random;

/** Decision logic only. No Minecraft imports, so it can be tested on its own. */
public class BotBrain {

    public static class Level {
        final String name;
        final int delayTicks;      // how old the bot's view of you is
        final float maxYaw;        // fastest turn, degrees per tick
        final float maxPitch;
        final double noise;        // aim error, blocks
        final boolean wtap, jumpReset, strafe;
        Level(String name, int delay, float yaw, float pitch, double noise,
              boolean wtap, boolean jumpReset, boolean strafe) {
            this.name = name; this.delayTicks = delay; this.maxYaw = yaw; this.maxPitch = pitch;
            this.noise = noise; this.wtap = wtap; this.jumpReset = jumpReset; this.strafe = strafe;
        }
    }

    public static final Level[] LEVELS = {
        new Level("Easy",   4, 12f,  8f, 0.25, false, false, false),
        new Level("Medium", 2, 25f, 15f, 0.12, true,  false, true),
        new Level("Hard",   1, 40f, 25f, 0.05, true,  true,  true),
        new Level("Max",    0, 60f, 40f, 0.00, true,  true,  true),
    };

    /** Positions are feet positions, as the client sees them. */
    public static class View {
        public double x, y, z, eyeHeight = 1.62;
        public float yaw, pitch;
        public float lookYaw;      // yaw 1.8 uses for hit detection (one tick behind)
        public boolean onGround;
        public int hurtTime, maxHurtTime = 10;
        public double tx, ty, tz;
        public int targetHurtTime;
    }

    public static class Action {
        public float yawDelta, pitchDelta;
        public boolean forward, back, left, right, jump, sprint, attack;
    }

    static final double REACH = 3.0;

    private final Random random;
    private final ArrayDeque<double[]> history = new ArrayDeque<double[]>();
    private Level level = LEVELS[1];
    private int strafeDir = 1, strafeTicks = 0, sinceClick = 100;
    private double noiseX, noiseY, noiseZ;

    public BotBrain(long seed) { random = new Random(seed); }
    public Level level() { return level; }
    public void nextLevel() {
        for (int i = 0; i < LEVELS.length; i++) {
            if (LEVELS[i] == level) { level = LEVELS[(i + 1) % LEVELS.length]; return; }
        }
    }
    public void setLevel(int i) { level = LEVELS[i]; }
    public void reset() { history.clear(); sinceClick = 100; }

    public Action tick(View v) {
        Action a = new Action();
        sinceClick++;

        // Reaction delay: act on where the opponent was delayTicks ago.
        history.addLast(new double[] {v.tx, v.ty, v.tz});
        while (history.size() > level.delayTicks + 1) history.removeFirst();
        double[] seen = history.peekFirst();

        if (strafeTicks-- <= 0) {
            strafeTicks = 6 + random.nextInt(12);
            strafeDir = random.nextBoolean() ? 1 : -1;
            noiseX = random.nextGaussian() * level.noise;
            noiseY = random.nextGaussian() * level.noise;
            noiseZ = random.nextGaussian() * level.noise;
        }

        // Aim: centre of the body horizontally, nearest comfortable height vertically.
        double eyeY = v.y + v.eyeHeight;
        double aimX = seen[0] + noiseX;
        double aimY = clamp(eyeY, seen[1] + 0.4, seen[1] + 1.5) + noiseY;
        double aimZ = seen[2] + noiseZ;
        double dx = aimX - v.x, dy = aimY - eyeY, dz = aimZ - v.z;
        double flat = Math.sqrt(dx * dx + dz * dz);
        float wantYaw = (float) Math.toDegrees(Math.atan2(dz, dx)) - 90f;
        float wantPitch = (float) -Math.toDegrees(Math.atan2(dy, flat));
        a.yawDelta = (float) clamp(wrap(wantYaw - v.yaw), -level.maxYaw, level.maxYaw);
        a.pitchDelta = (float) clamp(wantPitch - v.pitch, -level.maxPitch, level.maxPitch);

        // Click only if the crosshair will be on the real hitbox, so the bot never misses on purpose.
        double hit = rayDistance(v.x, eyeY, v.z, v.lookYaw, v.pitch + a.pitchDelta,
                                 v.tx, v.ty, v.tz);
        boolean canDamage = v.targetHurtTime <= 1; // red flash is nearly over
        if (hit >= 0 && hit <= REACH && canDamage && sinceClick >= 2) {
            a.attack = true;
            sinceClick = 0;
        }

        double distance = Math.sqrt((v.tx - v.x) * (v.tx - v.x) + (v.tz - v.z) * (v.tz - v.z));
        a.sprint = true;
        // W-tap: let go of W for the tick of the hit so sprint restarts for the next one.
        a.forward = !(level.wtap && a.attack);
        if (level.strafe && distance < 5.0) {
            if (strafeDir > 0) a.right = true; else a.left = true;
        }
        // Jump reset on the tick the hit arrives.
        a.jump = level.jumpReset && v.hurtTime > 0 && v.hurtTime == v.maxHurtTime && v.onGround;
        return a;
    }

    /** Fixed-rule prefilter for body-yaw clients. The normal game picker decides the click. */
    static void applyFixedRule(View v, Action action, float bodyYaw, float pitch) {
        double distance = rayDistance(v.x, v.y + v.eyeHeight, v.z, bodyYaw, pitch, v.tx, v.ty, v.tz);
        action.attack = distance >= 0 && distance <= REACH;
        action.forward = true;
        action.jump = v.onGround && v.hurtTime >= 8;
    }

    /** Distance along the look ray to a player hitbox (0.1 border as in 1.8), or -1 for a miss. */
    static double rayDistance(double ox, double oy, double oz, float yaw, float pitch,
                              double tx, double ty, double tz) {
        double yr = Math.toRadians(yaw), pr = Math.toRadians(pitch);
        double[] dir = {-Math.sin(yr) * Math.cos(pr), -Math.sin(pr), Math.cos(yr) * Math.cos(pr)};
        double[] o = {ox, oy, oz};
        double[] min = {tx - 0.4, ty - 0.1, tz - 0.4};
        double[] max = {tx + 0.4, ty + 1.9, tz + 0.4};
        double near = 0, far = Double.MAX_VALUE;
        for (int i = 0; i < 3; i++) {
            if (Math.abs(dir[i]) < 1e-9) {
                if (o[i] < min[i] || o[i] > max[i]) return -1;
                continue;
            }
            double t1 = (min[i] - o[i]) / dir[i], t2 = (max[i] - o[i]) / dir[i];
            near = Math.max(near, Math.min(t1, t2));
            far = Math.min(far, Math.max(t1, t2));
            if (near > far) return -1;
        }
        return near;
    }

    static double clamp(double v, double lo, double hi) { return v < lo ? lo : v > hi ? hi : v; }
    static float wrap(float deg) {
        deg %= 360f;
        if (deg >= 180f) deg -= 360f;
        if (deg < -180f) deg += 360f;
        return deg;
    }
}
