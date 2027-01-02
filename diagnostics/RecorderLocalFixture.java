package com.example;

import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.GuiMainMenu;
import net.minecraft.client.multiplayer.GuiConnecting;
import net.minecraft.client.multiplayer.ServerData;
import net.minecraftforge.common.MinecraftForge;
import net.minecraftforge.fml.common.Mod;
import net.minecraftforge.fml.common.event.FMLInitializationEvent;
import net.minecraftforge.fml.common.eventhandler.SubscribeEvent;
import net.minecraftforge.fml.common.gameevent.TickEvent;

/** Dev-only smoke driven by a disposable localhost server. Never shipped in a JAR. */
@Mod(modid = "recorderlocalfixture", version = "1", clientSideOnly = true)
public final class RecorderLocalFixture {
    private boolean joined;
    private int ticks;

    @Mod.EventHandler
    public void init(FMLInitializationEvent event) {
        MinecraftForge.EVENT_BUS.register(this);
    }

    @SubscribeEvent
    public void tick(TickEvent.ClientTickEvent event) {
        if (event.phase != TickEvent.Phase.END) return;
        Minecraft mc = Minecraft.getMinecraft();
        if (!joined && mc.currentScreen instanceof GuiMainMenu) {
            joined = true;
            System.setProperty("swordbot.recorder.unified", "true");
            mc.displayGuiScreen(new GuiConnecting(mc.currentScreen, mc,
                    new ServerData("Recorder fixture", "127.0.0.1:25575", false)));
        }
        if (mc.thePlayer == null || mc.theWorld == null) return;
        ticks++;
        if (ticks == 40) {
            Recorder.instance().start();
            if (!Recorder.instance().recording()) throw new IllegalStateException("Recorder fixture did not start");
            System.out.println("RECORDER_FIXTURE_STARTED");
        } else if (ticks == 240) {
            Recorder.instance().stop("manual", null);
        } else if (ticks == 265) {
            mc.shutdown();
        }
    }
}
