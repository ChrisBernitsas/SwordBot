import java.net.InetSocketAddress;
import java.net.SocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.Locale;
import java.util.UUID;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import io.netty.buffer.Unpooled;
import net.minecraft.server.MinecraftServer;
import org.apache.logging.log4j.LogManager;
import org.apache.logging.log4j.Logger;

/** Optional two-player round control on the server thread of the loopback diagnostics server. */
final class DuelRounds extends i {
    private static final Logger LOG = LogManager.getLogger("SwordBot");
    private static final String CHANNEL = "SwordBotRound";
    private static final String USAGE = "/round start [distance] [opponent] [seconds] (0 = no limit), /round reset, /round stop, /round status, /round cps <1–30>";
    static final String LATENCY_USAGE = "/round latency <human|bot> fixed <out_ms> <in_ms>, random <min_rtt> <max_rtt> <out_fraction>, or proxy";
    private static final int COUNTDOWN = 100;
    private static final double X = -443.5, Y = 4, Z = -618.5;
    private final RoundLatency latency = new RoundLatency();
    private JsonObject appliedLatency;
    private RoundKit humanKit = RoundKit.parse("diamond-wood"), botKit = RoundKit.parse("diamond-wood");
    private boolean telemetryEnabled = true;
    private int botCps = 10;
    private RoundTelemetry telemetry;
    private static boolean configured;
    private static DuelRounds active;

    private final MinecraftServer server;
    private final String humanName, botName;
    private boolean humanOpGranted;
    private final String sessionId = UUID.randomUUID().toString();
    private enum Phase { OFF, COUNTDOWN, FIGHTING, BETWEEN }
    private Phase phase = Phase.OFF;
    private boolean originalPvp;
    private String originalRegen, originalInventory;
    private int id, wins, losses, draws, goTick, startTick;
    private long startNs;
    private double distance = 8;
    private int limitSeconds;
    private String opponent = "fixed";
    private String lastResult = "No completed rounds";

    private DuelRounds(MinecraftServer server, String humanName, String botName) {
        this.server = server;
        this.humanName = humanName;
        this.botName = botName;
    }

    static void tick(MinecraftServer server) {
        if (!configured) {
            configured = true;
            String human = System.getProperty("swordbot.rounds.human");
            String bot = System.getProperty("swordbot.rounds.bot");
            if (human == null && bot == null) return;
            if (!"127.0.0.1".equals(server.u()) || !validName(human) || !validName(bot)
                    || human.equalsIgnoreCase(bot) || !(server.P() instanceof j)) {
                System.err.println("SwordBot rounds disabled: require a loopback server and two distinct account names.");
                return;
            }
            DuelRounds rounds = new DuelRounds(server, human, bot);
            ((j) server.P()).a(rounds);
            active = rounds;
            System.out.println("SwordBot rounds ready. Use /round status or /round start.");
        }
        if (active != null) {
            try {
                active.grantLocalOperator();
                active.advance();
            } catch (RuntimeException | LinkageError error) {
                LOG.error("SwordBot round tick failed", error);
                active.stopSafely("round_error");
            }
        }
    }

    static void shutdown() {
        if (active != null) active.stopSafely("server_shutdown");
    }

    private static boolean validName(String name) {
        return name != null && name.matches("[A-Za-z0-9_]{1,16}");
    }

    @Override public String c() { return "round"; }
    @Override public int compareTo(k other) { return c().compareTo(other.c()); }
    @Override public String c(m sender) { return USAGE; }
    @Override public boolean a(m sender) {
        return sender == server || (sender instanceof lf && humanName.equalsIgnoreCase(sender.e_()) && loopback((lf) sender));
    }

    @Override public void a(m sender, String[] args) throws bz {
        if (!a(sender)) throw new bz("Only the configured human or server console may manage rounds.");
        String command = args.length == 0 ? "status" : args[0].toLowerCase(Locale.ROOT);
        try {
            switch (command) {
                case "status":
                    if (args.length > 1) throw new IllegalArgumentException(USAGE);
                    sender.a(new fa("[SwordBot] " + phase.name().toLowerCase(Locale.ROOT) + ". "
                            + distance + " blocks, " + opponent + ". " + score() + ". " + lastResult + latencyLabel()
                            + " Bot cap " + botCps + " CPS."));
                    return;
                case "latency":
                    betweenRounds();
                    latency.configure(args);
                    sender.a(new fa("[SwordBot] Latency setting saved for the next round."));
                    return;
                case "kit":
                    betweenRounds();
                    if (args.length != 3 || !("human".equals(args[1]) || "bot".equals(args[1]))) {
                        throw new IllegalArgumentException("/round kit <human|bot> <armor-sword|legs-boots-sword|bedwars|diamond|p4-diamond|diamond-iron-sharp>");
                    }
                    RoundKit kit = RoundKit.parse(args[2]);
                    if ("human".equals(args[1])) humanKit = kit;
                    else botKit = kit;
                    sender.a(new fa("[SwordBot] Saved " + args[1] + " kit " + kit.name + "."));
                    return;
                case "cps":
                    betweenRounds();
                    if (args.length != 2 || !args[1].matches("[1-9]|[12][0-9]|30")) {
                        throw new IllegalArgumentException("/round cps <1–30>");
                    }
                    botCps = Integer.parseInt(args[1]);
                    sender.a(new fa("[SwordBot] Saved rolling bot cap of " + botCps + " CPS."));
                    return;
                case "telemetry":
                    betweenRounds();
                    if (args.length != 2 || !("on".equals(args[1]) || "off".equals(args[1]))) {
                        throw new IllegalArgumentException("/round telemetry <on|off>");
                    }
                    telemetryEnabled = "on".equals(args[1]);
                    sender.a(new fa("[SwordBot] Combat chat telemetry " + args[1] + "."));
                    return;
                case "stop":
                    if (args.length != 1) throw new IllegalArgumentException(USAGE);
                    stop("stopped");
                    return;
                case "reset":
                    if (args.length != 1) throw new IllegalArgumentException(USAGE);
                    prepare(distance, opponent, limitSeconds);
                    return;
                case "start":
                    if (args.length > 4) throw new IllegalArgumentException(USAGE);
                    double requested = args.length > 1 ? Double.parseDouble(args[1]) : distance;
                    String selected = args.length > 2 ? args[2].toLowerCase(Locale.ROOT) : opponent;
                    if (!Double.isFinite(requested) || requested < 1.5 || requested > 24) {
                        throw new IllegalArgumentException("Choose a starting distance from 1.5 to 24 blocks.");
                    }
                    if (!selected.matches("fixed|easy|medium|hard|max|p4|(v[34]|v2[ab]|[ab]223|overnight-[ab]|terrain-[ab]-(mid|final))-(greedy|sampled)")) throw new IllegalArgumentException(USAGE);
                    int seconds = args.length > 3 ? Integer.parseInt(args[3]) : 0;
                    if (seconds < 0 || seconds > 1800) throw new IllegalArgumentException("Choose 0 to 1800 seconds.");
                    prepare(requested, selected, seconds);
                    return;
                default: throw new IllegalArgumentException(USAGE);
            }
        } catch (IllegalArgumentException error) {
            if (error.getCause() != null) LOG.warn("SwordBot /round " + command + " failed", error);
            sender.a(new fa("[SwordBot] " + error.getMessage()));
        } catch (RuntimeException | LinkageError error) {
            LOG.error("SwordBot /round " + command + " failed", error);
            stopSafely("setup_error");
            sender.a(new fa("[SwordBot] Round command interrupted (" + error.getClass().getSimpleName()
                    + "). See the server console or server/logs/latest.log for the stack trace."));
        }
    }

    private void stopSafely(String reason) {
        try {
            stop(reason);
        } catch (RuntimeException | LinkageError error) {
            LOG.error("SwordBot round cleanup failed (" + reason + ")", error);
        }
    }

    private void betweenRounds() {
        if (phase == Phase.FIGHTING || phase == Phase.COUNTDOWN) {
            throw new IllegalArgumentException("Change settings between rounds. Use /round stop to end this fight.");
        }
    }

    private void prepare(double requested, String selected, int seconds) {
        lf human = human(), bot = bot();
        if (!pairReady(human, bot)) throw new IllegalArgumentException("Both configured players must be alone in the localhost Overworld.");
        if (phase == Phase.FIGHTING || phase == Phase.COUNTDOWN) {
            finish("reset", "aborted", human, bot);
        }
        appliedLatency = latency.apply(human, bot, true);
        if (phase == Phase.OFF) {
            originalPvp = server.aj();
            adk rules = server.a(0).Q();
            originalRegen = rules.a("naturalRegeneration");
            originalInventory = rules.a("keepInventory");
            rules.a("naturalRegeneration", "false");
            rules.a("keepInventory", "true");
        }
        phase = Phase.COUNTDOWN;
        server.g(false);
        distance = requested;
        opponent = selected;
        limitSeconds = seconds;
        id++;
        signal("round_ready", human, bot, details());
        resetPlayer(respawn(human), Z, 0, humanKit);
        resetPlayer(respawn(bot), Z + distance, 180, botKit);
        goTick = server.at() + COUNTDOWN;
        announce("Round " + id + " in 5 seconds. " + opponent + ", " + distance + " blocks." + latencyLabel());
    }

    private String latencyLabel() {
        if (appliedLatency == null) return "";
        JsonArray human = appliedLatency.getAsJsonArray("human");
        JsonArray bot = appliedLatency.getAsJsonArray("bot");
        return String.format(Locale.ROOT, " Added RTT human %.1f ms, bot %.1f ms.",
                human.get(0).getAsDouble() + human.get(1).getAsDouble(),
                bot.get(0).getAsDouble() + bot.get(1).getAsDouble());
    }

    private void grantLocalOperator() {
        if (humanOpGranted || !server.af() || !"iB4NANA_".equalsIgnoreCase(humanName)) return;
        lf human = human();
        if (!loopback(human)) return;
        server.P().a(server, "op " + human.e_());
        humanOpGranted = true;
    }

    private void publishCombat(lf bot) {
        JsonObject update = new JsonObject();
        update.addProperty("event", "round_stats");
        update.addProperty("session_id", sessionId);
        update.addProperty("round_id", id);
        update.add("combat", telemetry.botSummary());
        send(bot, update, true);
    }

    private void advance() {
        if (phase == Phase.OFF) return;
        lf human = human(), bot = bot();
        if (!pairReady(human, bot)) {
            stop("players_unavailable");
            return;
        }
        int tick = server.at();
        switch (phase) {
            case COUNTDOWN:
                if (human.bn() <= 0 || bot.bn() <= 0) {
                    finish("countdown_death", "aborted", human, bot);
                    return;
                }
                int remaining = goTick - tick;
                if (remaining > 0) {
                    if (remaining < COUNTDOWN && remaining % 20 == 0) announce("Round " + id + " in " + remaining / 20 + "…");
                    return;
                }
                resetPlayer(human, Z, 0, humanKit);
                resetPlayer(bot, Z + distance, 180, botKit);
                phase = Phase.FIGHTING;
                startTick = tick;
                startNs = System.nanoTime();
                telemetry = new RoundTelemetry(human.F(), bot.F(), humanKit, botKit);
                server.g(true);
                JsonObject start = details();
                start.add("human_feet", feet(human));
                start.add("bot_feet", feet(bot));
                signal("round_start", human, bot, start);
                announce("Round " + id + " — fight!");
                return;
            case FIGHTING:
                if (human.bn() > 0 && bot.bn() > 0) {
                    if ((tick - startTick) % 10 == 0) publishCombat(bot);
                    if (limitSeconds > 0 && tick - startTick >= limitSeconds * 20)
                        finish("administrative_limit", "truncated", human, bot);
                    return;
                }
                String result = human.bn() > 0 ? "win" : bot.bn() > 0 ? "loss" : "draw";
                if ("win".equals(result)) wins++;
                if ("loss".equals(result)) losses++;
                if ("draw".equals(result)) draws++;
                finish("death", result, human, bot);
                return;
            case BETWEEN:
                if (human.bn() <= 0) resetPlayer(respawn(human), Z, 0, humanKit);
                if (bot.bn() <= 0) resetPlayer(respawn(bot), Z + distance, 180, botKit);
                return;
            default: return;
        }
    }

    private void finish(String reason, String result, lf human, lf bot) {
        boolean hadStarted = phase == Phase.FIGHTING;
        int duration = hadStarted ? server.at() - startTick : 0;
        long milliseconds = hadStarted ? (System.nanoTime() - startNs) / 1_000_000 : 0;
        server.g(false);
        phase = Phase.BETWEEN;
        JsonObject event = details();
        event.addProperty("reason", reason);
        event.addProperty("result", result);
        event.addProperty("duration_ticks", duration);
        event.addProperty("duration_ms", milliseconds);
        if (human != null) event.addProperty("human_health", human.bn());
        if (bot != null) event.addProperty("bot_health", bot.bn());
        if (hadStarted && telemetry != null) {
            event.add("combat", telemetry.summary());
            if (telemetryEnabled) {
                String report = telemetry.botChat();
                if (report != null) announce(report);
            }
        }
        telemetry = null;
        signal("round_end", human, bot, event);
        lastResult = String.format(Locale.ROOT, "Round %d %s in %.2fs. HP human %s / bot %s",
                id, result, milliseconds / 1000., health(human), health(bot));
        announce(lastResult + ". " + score() + ".");
    }

    private void stop(String reason) {
        if (phase == Phase.OFF) return;
        lf human = human(), bot = bot();
        try {
            if (phase == Phase.COUNTDOWN || phase == Phase.FIGHTING) finish(reason, "aborted", human, bot);
            signal("round_stop", human, bot, details());
        } finally {
            server.g(originalPvp);
            adk rules = server.a(0).Q();
            rules.a("naturalRegeneration", originalRegen);
            rules.a("keepInventory", originalInventory);
            phase = Phase.OFF;
        }
        announce("Round manager stopped. " + score() + ".");
    }

    private JsonObject details() {
        JsonObject event = new JsonObject();
        event.addProperty("session_id", sessionId);
        event.addProperty("round_id", id);
        event.addProperty("server_tick", server.at());
        event.addProperty("distance", distance);
        event.addProperty("limit_seconds", limitSeconds);
        event.addProperty("opponent", opponent);
        event.addProperty("wins", wins);
        event.addProperty("losses", losses);
        event.addProperty("draws", draws);
        event.addProperty("chat_telemetry", telemetryEnabled);
        event.addProperty("bot_cps", botCps);
        event.add("latency_ms", appliedLatency);
        JsonObject kits = new JsonObject();
        kits.add("human", humanKit.details());
        kits.add("bot", botKit.details());
        event.add("kits", kits);
        return event;
    }

    static RoundTelemetry combat() {
        return active == null ? null : active.telemetry;
    }

    private void signal(String type, lf human, lf bot, JsonObject fields) {
        if (human != null) fields.addProperty("human_entity", human.F());
        if (bot != null) fields.addProperty("bot_entity", bot.F());
        DuelTrace.roundMarker(type, fields);
        fields.addProperty("event", type);
        send(human, fields, false);
        send(bot, fields, true);
    }

    private static void send(lf player, JsonObject fields, boolean bot) {
        if (!loopback(player)) return;
        fields.addProperty("bot", bot);
        byte[] payload = fields.toString().getBytes(StandardCharsets.UTF_8);
        player.a.a(new gg(CHANNEL, new em(Unpooled.wrappedBuffer(payload))));
    }

    private static JsonArray feet(lf player) {
        JsonArray position = new JsonArray();
        position.add(new com.google.gson.JsonPrimitive(player.s));
        position.add(new com.google.gson.JsonPrimitive(player.t));
        position.add(new com.google.gson.JsonPrimitive(player.u));
        return position;
    }

    private static String health(lf player) {
        return player == null ? "unavailable" : String.format(Locale.ROOT, "%.1f", player.bn());
    }

    private String score() { return wins + " wins, " + losses + " losses, " + draws + " draws"; }
    private lf human() { return server.ap().a(humanName); }
    private lf bot() { return server.ap().a(botName); }

    private boolean pairReady(lf human, lf bot) {
        return server.ap().v().size() == 2 && loopback(human) && loopback(bot) && human.am == 0 && bot.am == 0;
    }

    private static boolean loopback(lf player) {
        if (player == null || player.a == null || !player.a.a().g()) return false;
        SocketAddress socket = player.a.a().b();
        return socket instanceof InetSocketAddress && ((InetSocketAddress) socket).getAddress() != null
                && ((InetSocketAddress) socket).getAddress().isLoopbackAddress();
    }

    private void announce(String message) {
        lf human = human(), bot = bot();
        if (loopback(human)) human.a(new fa("[SwordBot] " + message));
        if (loopback(bot)) bot.a(new fa("[SwordBot] " + message));
        System.out.println("[SwordBot] " + message);
    }

    private lf respawn(lf player) {
        if (player.bn() > 0) return player;
        lf replacement = server.ap().a(player, 0, false);
        // The vanilla respawn packet handler installs this reference after recreation.
        replacement.a.b = replacement;
        return replacement;
    }

    private static void resetPlayer(lf player, double z, float yaw, RoundKit kit) {
        player.q(); // Dismount or leave a bed.
        player.n(); // Close the current container.
        player.a(player.c.b().a(0)); // Survival.
        player.bV(); // Clear active item use.
        player.bk(); // Remove potion effects.
        player.h(player.bu());
        player.cl().a(20);
        player.cl().a(20, .5f);
        player.r(); // Force the next health/food synchronization.
        player.Z = player.au = 0;
        player.d(false); // Sprinting.
        player.v = player.w = player.x = 0;
        player.O = 0;
        player.bi.a(0, kit.swordStack());
        for (int slot = 0; slot < kit.armor.length; slot++) {
            player.bi.b[slot] = kit.armorStack(slot);
        }
        player.bi.c = 0;
        player.a.a(new hi(0));
        player.a(player.bj); // Full inventory sync after selected-slot and equipment changes.
        player.a.a(X, Y, z, yaw, 0);
    }
}
