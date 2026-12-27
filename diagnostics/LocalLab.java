package com.example;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.GuiScreen;
import net.minecraft.client.gui.GuiMainMenu;
import net.minecraft.client.gui.GuiMultiplayer;
import net.minecraft.client.multiplayer.GuiConnecting;
import net.minecraft.client.multiplayer.ServerData;
import net.minecraftforge.common.MinecraftForge;
import net.minecraftforge.fml.common.Mod;
import net.minecraftforge.fml.common.event.FMLInitializationEvent;
import net.minecraftforge.fml.common.eventhandler.SubscribeEvent;
import net.minecraftforge.fml.common.gameevent.TickEvent;
import org.lwjgl.opengl.Display;

/** Opt-in lab artifact. Setup commands only; measured inputs come from the OS. */
@Mod(modid = "swordbotlocallab", version = "0.1", clientSideOnly = true)
public final class LocalLab {
    private static final String HOST = "127.0.0.1";
    private static final int PORT = 25565;
    private final Minecraft mc = Minecraft.getMinecraft();
    private final Path directory = new File(mc.mcDataDir, ".swordbot-local-lab").toPath();
    private int ticks;
    private Boolean originalPause;
    private int originalPerspective;
    private int originalSlot;

    @Mod.EventHandler
    public void init(FMLInitializationEvent event) {
        MinecraftForge.EVENT_BUS.register(this);
    }

    @SubscribeEvent
    public void onTick(TickEvent.ClientTickEvent event) {
        if (event.phase != TickEvent.Phase.END || ++ticks % 5 != 0) return;
        Path request = directory.resolve("request.json");
        if (!Files.isRegularFile(request)) return;
        JsonObject reply = new JsonObject();
        try {
            byte[] bytes = Files.readAllBytes(request);
            Files.delete(request);
            JsonObject input = new JsonParser().parse(new String(bytes, StandardCharsets.UTF_8)).getAsJsonObject();
            reply.add("token", input.get("token"));
            if (Math.abs(System.currentTimeMillis() - input.get("ms").getAsLong()) > 5000L) {
                throw new IllegalStateException("Expired localhost lab request");
            }
            execute(input.get("command").getAsString(), reply);
            reply.addProperty("ok", true);
        } catch (Exception error) {
            reply.addProperty("ok", false);
            reply.addProperty("error", error.getMessage());
        }
        try {
            Path temporary = directory.resolve("reply.tmp");
            Files.write(temporary, reply.toString().getBytes(StandardCharsets.UTF_8));
            Files.move(temporary, directory.resolve("reply.json"), StandardCopyOption.REPLACE_EXISTING,
                    StandardCopyOption.ATOMIC_MOVE);
        } catch (Exception error) {
            System.err.println("SwordBot localhost lab could not write its reply: " + error.getMessage());
        }
    }

    private boolean localConnection() throws IllegalAccessException {
        return mc.thePlayer != null && mc.getNetHandler() != null
                && Recorder.isLabSocket(Recorder.findChannel(mc.getNetHandler().getNetworkManager()));
    }

    private void execute(String command, JsonObject reply) throws IllegalAccessException, IOException {
        GuiScreen screen = mc.currentScreen;
        reply.addProperty("screen", screen == null ? "" : screen.getClass().getName());
        reply.addProperty("world_loaded", mc.theWorld != null);
        reply.addProperty("player_loaded", mc.thePlayer != null);
        reply.addProperty("network_handler", mc.getNetHandler() != null);
        if ("join".equals(command)) {
            if (localConnection()) return;
            if (mc.theWorld != null || mc.thePlayer != null || mc.getNetHandler() != null || mc.isIntegratedServerRunning()) {
                throw new IllegalStateException("Leave the current world or server before joining localhost");
            }
            if (screen instanceof GuiConnecting) throw new IllegalStateException("Finish or cancel the current connection first");
            // Lunar's web home uses a substitute screen. Only session state gates joining here.
            GuiScreen parent = screen == null ? new GuiMultiplayer(new GuiMainMenu()) : screen;
            mc.displayGuiScreen(new GuiConnecting(parent, mc,
                    new ServerData("SwordBot localhost lab", HOST + ":" + PORT, false)));
            return;
        }
        boolean connected = localConnection();
        reply.addProperty("connected", connected);
        if ("quit".equals(command)) {
            if (!connected && (mc.theWorld != null || mc.thePlayer != null || mc.getNetHandler() != null
                    || mc.isIntegratedServerRunning() || screen instanceof GuiConnecting)) {
                throw new IllegalStateException("Leave the active non-lab session before closing this client");
            }
            Recorder recorder = Recorder.instance();
            if (recorder != null && recorder.recording()) recorder.stop("manual", "Recording saved");
            mc.shutdown();
            return;
        }
        if (!connected) {
            if ("status".equals(command)) return;
            throw new IllegalStateException("Client is not in the IPv4 localhost lab world");
        }
        Recorder recorder = Recorder.instance();
        if (recorder == null) throw new IllegalStateException("Passive recorder initialization did not run");
        switch (command) {
            case "status": break;
            case "prepare":
                if (mc.thePlayer.getHealth() <= 0 || mc.isFullScreen()) {
                    throw new IllegalStateException("Use a live player in a windowed 1.8.9 client");
                }
                int previousSlot = mc.thePlayer.inventory.currentItem;
                if (mc.thePlayer.getHeldItem() != null) {
                    int emptySlot = -1;
                    for (int i = 0; i < 9; i++) {
                        if (mc.thePlayer.inventory.getStackInSlot(i) == null) { emptySlot = i; break; }
                    }
                    if (emptySlot < 0) throw new IllegalStateException("Leave at least one empty hotbar slot");
                    mc.thePlayer.inventory.currentItem = emptySlot;
                }
                if (originalPause == null) {
                    originalPause = mc.gameSettings.pauseOnLostFocus;
                    originalPerspective = mc.gameSettings.thirdPersonView;
                    originalSlot = previousSlot;
                }
                mc.gameSettings.pauseOnLostFocus = false;
                mc.gameSettings.thirdPersonView = 0;
                mc.thePlayer.setSprinting(false);
                mc.displayGuiScreen(null);
                break;
            case "release": mc.setIngameNotInFocus(); break;
            case "focus":
                if (!Display.isActive()) throw new IllegalStateException("Minecraft window failed to activate");
                mc.displayGuiScreen(null);
                mc.setIngameFocus();
                break;
            case "start":
                if (recorder.recording()) throw new IllegalStateException("An existing J recording is active");
                recorder.start();
                if (!recorder.recording()) throw new IllegalStateException("Passive recorder could not start");
                break;
            case "stop":
                if (recorder.recording()) recorder.stop("manual", "Recording saved");
                break;
            case "flush": recorder.flushRecording(); break;
            case "restore":
                if (originalPause != null) {
                    mc.setIngameNotInFocus();
                    mc.gameSettings.pauseOnLostFocus = originalPause;
                    mc.gameSettings.thirdPersonView = originalPerspective;
                    mc.thePlayer.inventory.currentItem = originalSlot;
                    originalPause = null;
                }
                break;
            default: throw new IllegalArgumentException("Unknown localhost lab setup command");
        }
        reply.addProperty("name", mc.thePlayer.getName());
        reply.addProperty("id", mc.thePlayer.getEntityId());
        reply.addProperty("recording", recorder.recording());
        reply.addProperty("screen", mc.currentScreen == null ? "" : mc.currentScreen.getClass().getName());
        reply.addProperty("focused", mc.inGameHasFocus);
        reply.addProperty("active", Display.isActive());
        reply.addProperty("pause", mc.gameSettings.pauseOnLostFocus);
        reply.addProperty("perspective", mc.gameSettings.thirdPersonView);
        reply.addProperty("empty_hand", mc.thePlayer.getHeldItem() == null);
        boolean armorEmpty = true;
        for (Object item : mc.thePlayer.inventory.armorInventory) armorEmpty &= item == null;
        reply.addProperty("armor_empty", armorEmpty);
        reply.addProperty("sprinting", mc.thePlayer.isSprinting());
        reply.addProperty("survival", mc.playerController.getCurrentGameType().getID() == 0);
    }
}
