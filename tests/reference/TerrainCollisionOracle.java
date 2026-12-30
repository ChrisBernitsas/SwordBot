// Runs the installed vanilla 1.8.9 AABB collision methods (MCP AxisAlignedBB).
public final class TerrainCollisionOracle {
    public static void main(String[] args) {
        java.util.Scanner input = new java.util.Scanner(System.in).useLocale(java.util.Locale.ROOT);
        while (input.hasNextDouble()) {
            double x = input.nextDouble(), y = input.nextDouble(), z = input.nextDouble();
            double dx = input.nextDouble(), dy = input.nextDouble(), dz = input.nextDouble();
            double radius = .6f / 2.;
            aug player = new aug(x-radius, y, z-radius, x+radius, y+1.8f, z+radius);
            aug[] walls = new aug[input.nextInt()];
            for (int i = 0; i < walls.length; i++) {
                walls[i] = new aug(input.nextDouble(),input.nextDouble(),input.nextDouble(),
                                   input.nextDouble(),input.nextDouble(),input.nextDouble());
            }
            for (aug wall : walls) dy = wall.b(player, dy);
            player = player.c(0, dy, 0);
            for (aug wall : walls) dx = wall.a(player, dx);
            player = player.c(dx, 0, 0);
            for (aug wall : walls) dz = wall.c(player, dz);
            System.out.printf(java.util.Locale.ROOT, "%.17g %.17g %.17g%n", x+dx,y+dy,z+dz);
        }
    }
}
