package com.example;

/** World-aligned support evidence from loaded full-block columns. */
final class TerrainSupport {
    static final int WIDTH = 536;
    private static final int[][] DIRECTIONS = {
        {0,-1}, {1,-1}, {1,0}, {1,1}, {0,1}, {-1,1}, {-1,0}, {-1,-1}
    };
    private static final int[] FAR = {24, 32, 48, 64};
    static final int UNKNOWN = Integer.MIN_VALUE;

    @FunctionalInterface
    interface Columns {
        // Highest full block's top, or minY for an empty search band.
        int surface(int x, int z, int minY, int maxY);
    }

    static void encode(float[] output, int index, double x, double y, double z,
                       double[] opponent, Columns columns) {
        int next = anchor(output, index, x, y, z, columns);
        if (opponent != null) anchor(output, next, opponent[0], opponent[1], opponent[2], columns);
    }

    private static int anchor(float[] row, int index, double x, double y, double z, Columns columns) {
        int bx = (int) Math.floor(x), by = (int) Math.floor(y), bz = (int) Math.floor(z);
        row[index++] = 1;
        index = point(row, index, by, columns.surface(bx, bz, by - 8, by + 3));
        for (int[] dir : DIRECTIONS) {
            int edge = index;
            row[index++] = 1;
            index += 2;
            boolean scanning = true;
            for (int step = 1; step <= 16; step++) {
                boolean keep = step == 2 || step == 4 || step == 6 || step == 8 || step == 12 || step == 16;
                if (!keep && !scanning) continue;
                int top = sample(columns, bx, by, bz, dir, step);
                if (keep) index = point(row, index, by, top);
                if (scanning && top < by - 1) {
                    row[edge] = step / 16f;
                    row[edge + (top == UNKNOWN ? 2 : 1)] = 1;
                    scanning = false;
                }
            }
            for (int step : FAR)
                index = point(row, index, by, sample(columns, bx, by, bz, dir, step));
        }
        return index;
    }

    private static int sample(Columns columns, int x, int y, int z, int[] dir, int step) {
        int stride = dir[0] != 0 && dir[1] != 0 ? (181 * step + 128) / 256 : step;
        return columns.surface(x + dir[0] * stride, z + dir[1] * stride, y - 8, y + 3);
    }

    private static int point(float[] row, int index, int y, int top) {
        row[index++] = top == UNKNOWN ? 0 : 1;
        row[index++] = top > y - 8 ? 1 : 0;
        row[index++] = top > y - 8 ? (top - y) / 8f : 0;
        return index;
    }
}
