import java.io.BufferedWriter;
import java.io.IOException;
import java.lang.reflect.Field;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.nio.file.StandardOpenOption;
import java.util.List;

import com.example.RecordingEvents;
import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import net.minecraft.server.MinecraftServer;

/** Main-thread trace capture with an optional round manager at the tick boundary. */
public final class DuelTrace {
    private static final ThreadLocal<MinecraftServer> ACTIVE = new ThreadLocal<>();
    private static final RecordingEvents EVENTS = new RecordingEvents();
    private static BufferedWriter out;
    private static boolean failed;

    private static void open(String path) throws IOException {
        out = Files.newBufferedWriter(Paths.get(path), StandardCharsets.UTF_8, StandardOpenOption.CREATE_NEW);
        EVENTS.add("start", ",\"schema\":1,\"kind\":\"vanilla-duel-server\"" + LocalCombatRules.traceFields());
        EVENTS.drainTo(out);
        out.flush();
        Runtime.getRuntime().addShutdownHook(new Thread(() -> {
            try {
                EVENTS.finish(failed ? "capture_error" : "shutdown");
                EVENTS.drainTo(out);
                out.close();
            } catch (IOException error) {
                System.err.println("SwordBot diagnostics could not close: " + error);
            }
        }));
    }

    public static void tickBegin(MinecraftServer server) {
        if (failed) return;
        if (out == null) {
            try {
                open(DuelTraceAgent.path);
            } catch (IOException error) {
                disable(error);
                return;
            }
        }
        ACTIVE.set(server);
        capture("tick_begin", -1, new JsonObject());
    }

    public static void tickEnd(MinecraftServer server) {
        if (out == null) return;
        capture("tick_end", -1, new JsonObject());
        DuelRounds.tick(server);
        ACTIVE.remove();
        try {
            EVENTS.drainTo(out);
            out.flush();
        } catch (IOException error) {
            disable(error);
        }
    }

    public static void livingBegin(lf player) { capture("living_begin", player.F(), new JsonObject()); }
    public static void livingEnd(lf player) { capture("living_end", player.F(), new JsonObject()); }
    public static void packetBegin(lm handler, ff<?> packet) { packet("begin", handler, packet); }
    public static void packetEnd(lm handler, ff<?> packet) { packet("end", handler, packet); }

    private static void packet(String phase, lm handler, ff<?> packet) {
        if (!active()) return;
        try {
            JsonObject event = new JsonObject();
            String kind;
            if (packet instanceof ip) {
                ip movement = (ip) packet;
                kind = "move";
                event.addProperty("ground", movement.f());
                if (movement.g()) event.add("reported_pos", vec(movement.a(), movement.b(), movement.c()));
                if (movement.h()) {
                    event.addProperty("yaw", movement.d());
                    event.addProperty("pitch", movement.e());
                }
            } else if (packet instanceof in && ((in) packet).a().name().equals("ATTACK")) {
                kind = "attack";
                int target = HIT_ID.getInt(packet);
                event.addProperty("target", target);
                RoundTelemetry combat = DuelRounds.combat();
                if (combat != null) combat.attack("begin".equals(phase), handler.b, target);
            } else if (packet instanceof is) {
                kind = "action";
                String action = ((is) packet).b().name();
                event.addProperty("action", action);
                RoundTelemetry combat = DuelRounds.combat();
                if (combat != null && "end".equals(phase)) {
                    if ("START_SPRINTING".equals(action) && handler.b.aw()) {
                        combat.sprintAction(handler.b.F(), true);
                    } else if ("STOP_SPRINTING".equals(action) && !handler.b.aw()) {
                        combat.sprintAction(handler.b.F(), false);
                    }
                }
            } else if (packet instanceof ir && ((ir) packet).c().name().equals("RELEASE_USE_ITEM")) {
                kind = "release";
            } else if (packet instanceof ja) {
                kind = "use";
                event.addProperty("face", ((ja) packet).b());
                event.add("stack", stackFields(((ja) packet).c()));
            } else if (packet instanceof iv) {
                kind = "slot";
                event.addProperty("slot", ((iv) packet).a());
            } else {
                return;
            }
            capture(kind + "_" + phase, handler.b.F(), event);
        } catch (Exception error) {
            disable(error);
        }
    }

    public static void damageBegin(lf target, ow source, float amount) {
        if (!active()) return;
        if (source == ow.i) {
            JsonObject event = new JsonObject();
            event.addProperty("incoming", amount);
            capture("fall_damage_begin", target.F(), event);
            return;
        }
        if (!(source.j() instanceof lf)) return;
        JsonObject event = new JsonObject();
        event.addProperty("attacker", source.j().F());
        event.addProperty("incoming", amount);
        RoundTelemetry combat = DuelRounds.combat();
        if (combat != null) {
            try {
                combat.damageBegin(target, (lf) source.j(), amount, LAST_DAMAGE.getFloat(target));
            } catch (IllegalAccessException error) {
                disable(error);
            }
        }
        capture("damage_begin", target.F(), event);
    }

    public static void damageEnd(boolean accepted, lf target, ow source) {
        if (!active()) return;
        if (source == ow.i) {
            JsonObject event = new JsonObject();
            event.addProperty("accepted", accepted);
            capture("fall_damage_end", target.F(), event);
            return;
        }
        if (!(source.j() instanceof lf)) return;
        JsonObject event = new JsonObject();
        event.addProperty("attacker", source.j().F());
        event.addProperty("accepted", accepted);
        RoundTelemetry combat = DuelRounds.combat();
        if (combat != null) combat.damageEnd(target, (lf) source.j(), accepted);
        capture("damage_end", target.F(), event);
    }

    public static void outbound(lm handler, ff<?> packet) {
        if (!active() || !(packet instanceof hm || packet instanceof gi || packet instanceof hp || packet instanceof gf)) return;
        try {
            JsonObject event = new JsonObject();
            if (packet instanceof hm) {
                int target = VELOCITY_ID.getInt(packet);
                event.addProperty("target", target);
                RoundTelemetry combat = DuelRounds.combat();
                if (combat != null) combat.velocity(handler.b.F(), target,
                        WIRE[0].getInt(packet), WIRE[1].getInt(packet), WIRE[2].getInt(packet));
                JsonArray wire = new JsonArray();
                for (Field axis : WIRE) wire.add(new com.google.gson.JsonPrimitive(axis.getInt(packet)));
                event.add("raw", wire);
                capture("velocity_send", handler.b.F(), event);
            } else if (packet instanceof hp) {
                event.addProperty("health", HEALTH.getFloat(packet));
                capture("health_send", handler.b.F(), event);
            } else if (packet instanceof gf) {
                int slot = SLOT_INDEX.getInt(packet);
                if (SLOT_WINDOW.getInt(packet) != 0 || slot < 36 || slot >= 45) return;
                event.addProperty("slot", slot - 36);
                event.add("stack", stackFields((zx) SLOT_STACK.get(packet)));
                capture("hotbar_slot_send", handler.b.F(), event);
            } else if (STATUS_CODE.getByte(packet) == 2) {
                event.addProperty("target", STATUS_ID.getInt(packet));
                capture("hurt_send", handler.b.F(), event);
            }
        } catch (Exception error) {
            disable(error);
        }
    }

    public static void shutdownRounds(MinecraftServer server) {
        ACTIVE.set(server);
        try {
            DuelRounds.shutdown();
        } finally {
            ACTIVE.remove();
        }
    }

    static void roundMarker(String type, JsonObject fields) {
        if (!active()) return;
        String json = fields.toString();
        EVENTS.add(type, "," + json.substring(1, json.length() - 1));
    }

    private static boolean active() { return !failed && ACTIVE.get() != null; }

    private static void capture(String type, int player, JsonObject event) {
        if (!active()) return;
        try {
            MinecraftServer server = ACTIVE.get();
            List<lf> players = server.ap().v();
            if (players.size() != 2 || players.get(0).am != players.get(1).am) return;
            // MinecraftServer increments its counter inside tick().
            int tick = server.at() + (type.equals("tick_begin") ? 1 : 0);
            event.addProperty("tick", tick);
            event.addProperty("player", player);
            JsonArray states = new JsonArray();
            for (lf p : players) states.add(state(p));
            event.add("states", states);
            String json = event.toString();
            EVENTS.add(type, "," + json.substring(1, json.length() - 1));
        } catch (Exception error) {
            disable(error);
        }
    }

    private static JsonObject state(lf p) throws IllegalAccessException {
        JsonObject state = new JsonObject();
        state.addProperty("id", p.F());
        state.add("pos", vec(p.s, p.t, p.u));
        state.add("motion", vec(p.v, p.w, p.x));
        state.addProperty("yaw", p.y);
        state.addProperty("pitch", p.z);
        state.addProperty("ground", p.C);
        state.addProperty("sprinting", p.aw());
        state.addProperty("sneaking", p.av());
        state.addProperty("blocking", p.bW());
        state.addProperty("fall", p.O);
        state.addProperty("health", p.bn());
        state.addProperty("armor", p.br());
        state.addProperty("resistance", p.Z);
        state.addProperty("max_resistance", p.aD);
        state.addProperty("hurt", p.au);
        state.addProperty("last_damage", LAST_DAMAGE.getFloat(p));
        zx stack = p.bA();
        state.addProperty("item", stack == null ? 0 : zw.b(stack.b()));
        return state;
    }

    private static JsonObject stackFields(zx stack) {
        if (stack == null) return null;
        JsonObject data = new JsonObject();
        data.addProperty("id", zw.b(stack.b()));
        data.addProperty("damage", stack.h());
        data.addProperty("count", stack.b);
        return data;
    }

    private static JsonArray vec(double x, double y, double z) {
        JsonArray array = new JsonArray();
        array.add(new com.google.gson.JsonPrimitive(x));
        array.add(new com.google.gson.JsonPrimitive(y));
        array.add(new com.google.gson.JsonPrimitive(z));
        return array;
    }

    private static void disable(Exception error) {
        if (!failed) System.err.println("SwordBot diagnostics disabled: " + error);
        failed = true;
    }

    private static Field field(Class<?> owner, String name) {
        try {
            Field field = owner.getDeclaredField(name);
            field.setAccessible(true);
            return field;
        } catch (ReflectiveOperationException error) {
            throw new IllegalStateException(error);
        }
    }

    private static final Field SLOT_WINDOW = field(gf.class, "a");
    private static final Field SLOT_INDEX = field(gf.class, "b");
    private static final Field SLOT_STACK = field(gf.class, "c");
    private static final Field HEALTH = field(hp.class, "a");
    private static final Field HIT_ID = field(in.class, "a");
    private static final Field LAST_DAMAGE = field(pr.class, "aX");
    private static final Field STATUS_ID = field(gi.class, "a");
    private static final Field STATUS_CODE = field(gi.class, "b");
    private static final Field VELOCITY_ID = field(hm.class, "a");
    private static final Field[] WIRE = {field(hm.class, "b"), field(hm.class, "c"), field(hm.class, "d")};
}
