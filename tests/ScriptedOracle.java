package com.example;

/** Emits deterministic vectors for the Python ScriptedOpponent port. */
public final class ScriptedOracle {
    private static String bits(float value) {
        return Integer.toHexString(Float.floatToRawIntBits(value));
    }

    public static void main(String[] args) {
        for (int level = 0; level < BotBrain.LEVELS.length; level++) {
            BotBrain brain = new BotBrain(93852);
            brain.setLevel(level);
            for (int tick = 0; tick < 160; tick++) {
                BotBrain.View view = new BotBrain.View();
                view.x = (tick % 5) / 8.0;
                view.y = tick % 17 == 8 ? 4.5 : 4.0;
                view.z = (tick % 7) / 8.0;
                view.eyeHeight = 1.62f;
                view.yaw = tick % 13 == 0 ? 725.0f : tick % 7 - 3.0f;
                view.lookYaw = view.yaw;
                view.pitch = tick % 9 - 4.0f;
                view.onGround = tick % 17 != 8;
                view.hurtTime = tick % 19 == 0 ? 10 : 0;
                view.tx = (tick % 11 - 5) / 8.0;
                view.ty = tick % 13 == 5 ? 4.5 : 4.0;
                view.tz = 1.75 + (tick % 16) / 8.0;
                view.targetHurtTime = tick % 11 < 3 ? 7 : 0;
                BotBrain.Action action = brain.tick(view);
                float scale = 1.0f; // The Forge sensitivity formula at its default 0.5.
                int mx = Math.round(action.yawDelta / (scale * 0.15f));
                int my = Math.round(-action.pitchDelta / (scale * 0.15f));
                float yaw = (float) (view.yaw + mx * scale * 0.15);
                float pitch = (float) (view.pitch - my * scale * 0.15);
                pitch = Math.max(-90f, Math.min(90f, pitch));
                int flags = (action.attack ? 1 : 0) | (action.forward ? 2 : 0) | (action.left ? 4 : 0)
                        | (action.right ? 8 : 0) | (action.jump ? 16 : 0) | (action.sprint ? 32 : 0);
                System.out.println(bits(yaw) + " " + bits(pitch) + " " + flags);
            }
        }
    }
}
