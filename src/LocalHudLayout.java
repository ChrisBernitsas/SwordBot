package com.example;

import java.io.File;
import java.io.IOException;
import java.nio.file.Files;
import java.util.Arrays;
import java.util.Properties;

import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.Gui;
import net.minecraft.client.gui.GuiScreen;
import net.minecraft.client.gui.GuiButton;
import net.minecraft.client.gui.ScaledResolution;
import net.minecraft.client.renderer.GlStateManager;

/** Persisted HUD layout and visibility using scaled screen coordinates. */
final class LocalHudLayout {
    final Panel keys = new Panel(5, 5, 149, 124);
    final Panel stats = new Panel(5, 190, 218, 127);
    static final String[] KEY_LABELS = {"W", "A", "S", "D", "Space", "Shift", "Sprint", "LMB", "RMB"};
    static final String[] STAT_LABELS = {"Title", "Incoming / blocked", "HP saved", "Hit types",
            "Override breakdown", "Outgoing", "Sprint resets", "Movement reset causes",
            "Use / key reset causes", "Ambiguous resets"};
    final Panel detail = new Panel(5, 105, 290, 80);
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
                detail.load(saved, "detail", 1);
                if (keys.mode == 2) {
                    keys.mode = 1;
                    detail.mode = 1;
                }
            } catch (IOException | IllegalArgumentException error) {
                System.err.println("SwordBot HUD settings: " + error);
            }
        }
    }

    void save() {
        Properties saved = new Properties();
        keys.save(saved, "keys");
        stats.save(saved, "stats");
        detail.save(saved, "detail");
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

    GuiScreen editor(Runnable drawKeys, Runnable drawStats, Runnable drawDetail, GuiScreen parent) {
        return new GuiScreen() {
            private Panel selected;
            private int startX, startY, panelX, panelY;
            private float startScale;
            private boolean resizing, settings;

            @Override public void initGui() {
                buttonList.clear();
                buttonList.add(new GuiButton(0, width / 2 - 55, 16, 110, 20, settings ? "Layout" : "Visibility"));
                if (!settings) return;
                int center = width / 2;
                buttonList.add(new GuiButton(1, center - 153, 40, 101, 20, label("Keystrokes", keys.mode != 0)));
                buttonList.add(new GuiButton(2, center - 50, 40, 101, 20, label("Stats", stats.mode != 0)));
                buttonList.add(new GuiButton(3, center + 53, 40, 101, 20, label("Diagnostics", detail.mode != 0)));
                elements(keys, KEY_LABELS, 10, 65);
                elements(stats, STAT_LABELS, 30, 136);
            }

            private void elements(Panel panel, String[] names, int id, int y) {
                for (int i = 0; i < names.length; i++) {
                    buttonList.add(new GuiButton(id + i, width / 2 - 153 + i % 3 * 103,
                            y + i / 3 * 17, 101, 16, label(names[i], panel.visible(i))));
                }
            }

            private String label(String name, boolean enabled) { return (enabled ? "+ " : "- ") + name; }

            @Override protected void actionPerformed(GuiButton button) {
                int id = button.id;
                if (id == 0) settings = !settings;
                else if (id == 1) keys.mode ^= 1;
                else if (id == 2) stats.mode ^= 1;
                else if (id == 3) detail.mode ^= 1;
                else if (id >= 30) stats.hidden ^= 1 << (id - 30);
                else if (id >= 10) keys.hidden ^= 1 << (id - 10);
                initGui();
            }

            @Override public void drawScreen(int x, int y, float partial) {
                drawDefaultBackground();
                drawCenteredString(fontRendererObj, "Drag a HUD or its resize handle. Esc returns to settings.", width / 2, 4, 0xFFFFFF);
                if (!settings) {
                    draw(keys, drawKeys);
                    draw(stats, drawStats);
                    draw(detail, drawDetail);
                }
                for (Panel panel : Arrays.asList(keys, stats, detail)) {
                    if (settings) break;
                    int right = panel.x + panel.width(), bottom = panel.y + panel.height();
                    Gui.drawRect(right - 8, bottom - 8, right, bottom, 0xFF81C4EE);
                }
                super.drawScreen(x, y, partial);
            }

            @Override protected void mouseClicked(int x, int y, int button) throws IOException {
                boolean inSettings = settings;
                super.mouseClicked(x, y, button);
                if (button != 0 || settings || inSettings || y >= 16 && y < 36
                        && Math.abs(x - width / 2) <= 55) return;
                for (Panel panel : Arrays.asList(detail, stats, keys)) {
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
            @Override protected void keyTyped(char character, int key) throws IOException {
                if (key == org.lwjgl.input.Keyboard.KEY_ESCAPE) mc.displayGuiScreen(parent);
                else super.keyTyped(character, key);
            }
            @Override public void onGuiClosed() { save(); }
            @Override public boolean doesGuiPauseGame() { return false; }
        };
    }

    static final class Panel {
        int x, y, mode, hidden, logicalWidth, logicalHeight;
        float scale = 1;

        Panel(int x, int y, int width, int height) {
            this.x = x; this.y = y;
            logicalWidth = width; logicalHeight = height;
        }

        boolean visible(int item) { return (hidden & (1 << item)) == 0; }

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
            hidden = Integer.parseInt(p.getProperty(key + ".hidden", "0"));
            scale = scale(Float.parseFloat(p.getProperty(key + ".scale", "1")));
        }

        void save(Properties p, String key) {
            p.setProperty(key + ".x", Integer.toString(x));
            p.setProperty(key + ".y", Integer.toString(y));
            p.setProperty(key + ".mode", Integer.toString(mode));
            p.setProperty(key + ".hidden", Integer.toString(hidden));
            p.setProperty(key + ".scale", Float.toString(scale));
        }
    }
}
