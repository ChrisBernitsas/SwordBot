import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.net.ConnectException;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Random;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;

/** Round-only control of the local transport proxy, verified against its two live upstream ports. */
final class RoundLatency {
    private static final int CONTROL_PORT = Integer.getInteger("swordbot.rounds.proxy.control", 25568);
    private final Map<String, Plan> plans = new LinkedHashMap<>();
    private final Random random = new Random();

    void configure(String[] args) {
        if (args.length < 3 || (!"human".equals(args[1]) && !"bot".equals(args[1]))) {
            throw new IllegalArgumentException(DuelRounds.LATENCY_USAGE);
        }
        if (args.length == 3 && "proxy".equals(args[2])) {
            plans.remove(args[1]);
            return;
        }
        if (args.length == 5 && "fixed".equals(args[2])) {
            double out = bounded(args[3], 300), in = bounded(args[4], 300);
            plans.put(args[1], new Plan(out + in, out + in, out + in == 0 ? .5 : out / (out + in)));
        } else if (args.length == 6 && "random".equals(args[2])) {
            double low = bounded(args[3], 300), high = bounded(args[4], 300);
            double outboundFraction = bounded(args[5], 1);
            if (low > high) throw new IllegalArgumentException("Minimum RTT exceeds maximum RTT.");
            plans.put(args[1], new Plan(low, high, outboundFraction));
        } else {
            throw new IllegalArgumentException(DuelRounds.LATENCY_USAGE);
        }
    }

    private static double bounded(String text, double maximum) {
        double number = Double.parseDouble(text);
        if (!Double.isFinite(number) || number < 0 || number > maximum) {
            throw new IllegalArgumentException("Latency value must be between 0 and " + maximum + ".");
        }
        return number;
    }

    JsonObject apply(lf human, lf bot, boolean update) {
        JsonObject peers = new JsonObject();
        peers.addProperty("human", peer(human));
        peers.addProperty("bot", peer(bot));
        JsonObject changes = new JsonObject();
        if (update) plans.forEach((role, plan) -> changes.add(role, plan.sample(random)));
        JsonObject request = new JsonObject();
        request.add("peers", peers);
        request.add("delays", changes);
        try (Socket socket = new Socket()) {
            socket.connect(new InetSocketAddress("127.0.0.1", CONTROL_PORT), 150);
            socket.setSoTimeout(250);
            socket.getOutputStream().write((request.toString() + "\n").getBytes(StandardCharsets.UTF_8));
            BufferedReader response = new BufferedReader(new InputStreamReader(socket.getInputStream(), StandardCharsets.UTF_8));
            String line = response.readLine();
            if (line == null) throw new IOException("Latency proxy closed without responding");
            JsonObject reply = new JsonParser().parse(line).getAsJsonObject();
            if (reply.has("delays")) return reply.getAsJsonObject("delays");
            if (!reply.has("error")) throw new IOException("Latency proxy returned neither delays nor an error");
            if (!plans.isEmpty()) throw new IllegalArgumentException(reply.get("error").getAsString());
        } catch (ConnectException error) {
            if (!plans.isEmpty()) throw unavailable(error);
        } catch (IOException | com.google.gson.JsonParseException | IllegalStateException error) {
            throw unavailable(error);
        }
        return null;
    }

    private static IllegalArgumentException unavailable(Exception error) {
        return new IllegalArgumentException("Round latency unavailable. Start the loopback proxy and check player ports.", error);
    }

    private static int peer(lf player) {
        return ((InetSocketAddress) player.a.a().b()).getPort();
    }

    private static final class Plan {
        final double low, high, fraction;
        Plan(double low, double high, double fraction) {
            this.low = low;
            this.high = high;
            this.fraction = fraction;
        }
        JsonArray sample(Random random) {
            double rtt = low == high ? low : low + random.nextDouble() * (high - low);
            double outgoing = rtt * fraction;
            JsonArray pair = new JsonArray();
            pair.add(new com.google.gson.JsonPrimitive(outgoing));
            pair.add(new com.google.gson.JsonPrimitive(rtt - outgoing));
            return pair;
        }
    }
}
