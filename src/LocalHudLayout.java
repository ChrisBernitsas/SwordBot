package com.example;

import java.io.File;
import java.io.IOException;
import java.nio.file.Files;
import java.util.Arrays;
import java.util.Properties;

import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.Gui;
import net.minecraft.client.gui.GuiScreen;
import net.minecraft.client.gui.ScaledResolution;
import net.minecraft.client.renderer.GlStateManager;

/** Two independent HUD panels, using scaled screen coordinates. */
final class LocalHudLayout {
    final Panel keys = new Panel(5, 5, 149, 124);
    final Panel stats = new Panel(5, 190, 218, 127);
    private final Minecraft mc;
    private final File file;

    LocalHudLayout(Minecraft mc) {
        this.mc = mc;
        file = new File(mc.mcDataDir, "config/swordbot-huds.properties");
        Properties saved = new Properties();
        if (file.isFile()) {
            try (java.io.InputStream in = Files.newInputStream(file.toPath())) {
                saved.load(in);
                keys.load(saved, "keys", 2);
                stats.load(saved, "stats", 1);
            } catch (IOException | IllegalArgumentException error) {
                System.err.println("SwordBot HUD settings: " + error);
            }
        }
    }

    void save() {
        Properties saved = new Properties();
        keys.save(saved, "keys");
        stats.save(saved, "stats");
        try {
            Files.createDirectories(file.toPath().getParent());
            try (java.io.OutputStream out = Files.newOutputStream(file.toPath())) {
                saved.store(out, "SwordBot local HUD layout");
            }
        } catch (IOException error) {
            System.err.println("SwordBot HUD settings: " + error);
        }
    }

    void draw(Panel panel, Runnable content) {
        ScaledResolution res = new ScaledResolution(mc);
        panel.clamp(res.getScaledWidth(), res.getScaledHeight());
        GlStateManager.pushMatrix();
        try {
            GlStateManager.translate(panel.x, panel.y, 0);
            GlStateManager.scale(panel.scale, panel.scale, 1);
            content.run();
        } finally {
            GlStateManager.popMatrix();
        }
    }

    GuiScreen editor(Runnable drawKeys, Runnable drawStats) {
        return new GuiScreen() {
            private Panel selected;
            private int startX, startY, panelX, panelY;
            private float startScale;
            private boolean resizing;

            @Override public void drawScreen(int x, int y, float partial) {
                drawDefaultBackground();
                drawCenteredString(fontRendererObj, "Drag either HUD. Drag its corner to resize. Esc saves.", width / 2, 4, 0xFFFFFF);
                draw(keys, drawKeys);
                draw(stats, drawStats);
                for (Panel panel : Arrays.asList(keys, stats)) {
                    int right = panel.x + panel.width(), bottom = panel.y + panel.height();
                    Gui.drawRect(right - 8, bottom - 8, right, bottom, 0xFF81C4EE);
                }
            }

            @Override protected void mouseClicked(int x, int y, int button) {
                if (button != 0) return;
                for (Panel panel : Arrays.asList(stats, keys)) {
                    int offX = x - panel.x, offY = y - panel.y;
                    if (offX < 0 || offX >= panel.width() || offY < 0 || offY >= panel.height()) continue;
                    selected = panel;
                    startX = x;
                    startY = y;
                    panelX = panel.x;
                    panelY = panel.y;
                    startScale = panel.scale;
                    resizing = offX >= panel.width() - 10 && offY >= panel.height() - 10;
                    return;
                }
            }

            @Override protected void mouseClickMove(int x, int y, int button, long elapsed) {
                if (selected == null) return;
                if (resizing) {
                    selected.scale = Panel.scale(startScale + (x - startX) / (float) selected.logicalWidth);
                } else {
                    selected.x = panelX + x - startX;
                    selected.y = panelY + y - startY;
                }
                selected.clamp(width, height);
            }

            @Override protected void mouseReleased(int x, int y, int button) { selected = null; }
            @Override public void onGuiClosed() { save(); }
            @Override public boolean doesGuiPauseGame() { return false; }
        };
    }

    static final class Panel {
        int x, y, mode, logicalWidth, logicalHeight;
        float scale = 1;

        Panel(int x, int y, int width, int height) {
            this.x = x; this.y = y;
            logicalWidth = width; logicalHeight = height;
        }

        int width() { return Math.round(logicalWidth * scale); }
        int height() { return Math.round(logicalHeight * scale); }
        static float scale(float value) { return Math.max(.5f, Math.min(2f, Float.isFinite(value) ? value : 1f)); }

        void clamp(int screenWidth, int screenHeight) {
            x = Math.max(0, Math.min(x, screenWidth - width()));
            y = Math.max(0, Math.min(y, screenHeight - height()));
        }

        void load(Properties p, String key, int maxMode) {
            x = Integer.parseInt(p.getProperty(key + ".x", Integer.toString(x)));
            y = Integer.parseInt(p.getProperty(key + ".y", Integer.toString(y)));
            mode = Math.max(0, Math.min(maxMode, Integer.parseInt(p.getProperty(key + ".mode", "0"))));
            scale = scale(Float.parseFloat(p.getProperty(key + ".scale", "1")));
        }

        void save(Properties p, String key) {
            p.setProperty(key + ".x", Integer.toString(x));
            p.setProperty(key + ".y", Integer.toString(y));
            p.setProperty(key + ".mode", Integer.toString(mode));
            p.setProperty(key + ".scale", Float.toString(scale));
        }
    }
}
