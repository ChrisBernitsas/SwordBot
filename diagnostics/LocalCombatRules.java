/** Optional melee parameter overrides for player targets on the loopback laboratory server. */
public final class LocalCombatRules {
    private static final double[] VANILLA = {
        .4f, .4f, .5f, .1, .4f, 2., 2., 0
    };
    private static final double[] values = read();

    private static double[] read() {
        String text = System.getProperty("swordbot.combat.rules", "");
        if (text.isEmpty()) return null;
        String[] fields = text.split(",", -1);
        if (fields.length != VANILLA.length) throw new IllegalArgumentException("Expected eight combat rule fields");
        double[] result = new double[fields.length];
        for (int i = 0; i < fields.length; i++) {
            double v = Double.parseDouble(fields[i]);
            double lo = (i == 5 || i == 6) ? 1 : 0;
            double hi = i == 7 ? 20 : (lo == 1 ? 16 : 4);
            if (!Double.isFinite(v) || v < lo || v > hi || (i == 7 && v != (int)v))
                throw new IllegalArgumentException("Invalid combat rule at index " + i);
            result[i] = v;
        }
        result[2] = (float)result[2];
        return result;
    }

    static boolean enabled() { return values != null; }

    public static double parameter(pk target, int index) {
        return target instanceof lf ? values[index] : VANILLA[index];
    }

    public static float sprintHorizontal(pk target) {
        return (float)parameter(target, 2);
    }

    public static float resistanceThreshold(float vanilla, pr target) {
        return target instanceof lf && values[7] != 0 ? Math.max(0, vanilla * 2 - (float)values[7]) : vanilla;
    }

    static String traceFields() {
        return values == null ? "" : ",\"combat_rules\":" + java.util.Arrays.toString(values);
    }
}
