/** Invokes the pinned server's base knockback without a game, world, or external session. */
public final class LocalCombatRulesCheck {
    public static void main(String[] argv) throws Exception {
        for (String owner : new String[]{"pr", "wn", "lf"}) Class.forName(owner).getDeclaredMethods();
        java.lang.reflect.Field field = sun.misc.Unsafe.class.getDeclaredField("theUnsafe");
        field.setAccessible(true);
        sun.misc.Unsafe unsafe = (sun.misc.Unsafe)field.get(null);
        lf target = (lf)unsafe.allocateInstance(lf.class);
        java.lang.reflect.Field random = pk.class.getDeclaredField("V");
        random.setAccessible(true);
        random.set(target, new java.util.Random(1L));
        target.by().b(vy.c);
        target.v = .2;
        target.w = -.2;
        target.x = -.1;
        target.a(null, 0.f, -1., 0.);
        double wantX = .4f + Double.parseDouble(argv[0]);
        double wantZ = -Double.parseDouble(argv[0]) / 2;
        if (target.v != wantX || target.w != .4f - .1 || target.x != wantZ)
            throw new AssertionError("unexpected vanilla/experimental knockback: " + target.v + ", " + target.w + ", " + target.x);
        System.out.println(target.v + " " + target.w + " " + target.x);
    }
}
