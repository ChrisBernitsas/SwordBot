package com.example;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.Properties;

import org.apache.logging.log4j.LogManager;

final class SwordBotSettings {
    static final String DEFAULT_MODEL = "B223";
    private final Path file;
    String model = DEFAULT_MODEL;
    int cps = 10;
    int localDifficulty = 1;
    boolean sampled;
    String target = "";

    SwordBotSettings(Path file) {
        this.file = file;
        Properties p = new Properties();
        if (!Files.isRegularFile(file)) return;
        try (InputStream input = Files.newInputStream(file)) {
            p.load(input);
            String selected = p.getProperty("model", DEFAULT_MODEL);
            if (CompMcModels.ROWS.isEmpty() || CompMcModels.find(selected) != null) model = selected;
            cps = boundedCps(p.getProperty("cps", "10"));
            localDifficulty = Math.max(0, Math.min(BotBrain.LEVELS.length,
                    Integer.parseInt(p.getProperty("localDifficulty", "1"))));
            sampled = Boolean.parseBoolean(p.getProperty("sampled", "false"));
            target = CompMcScope.targetName(p.getProperty("target", ""));
        } catch (IOException | IllegalArgumentException e) {
            LogManager.getLogger("SwordBot").warn("SwordBot settings could not be read", e);
        }
    }

    static int boundedCps(String value) {
        return Math.max(1, Math.min(30, Integer.parseInt(value)));
    }

    void save() {
        Properties p = new Properties();
        p.setProperty("model", model);
        p.setProperty("localDifficulty", Integer.toString(localDifficulty));
        p.setProperty("cps", Integer.toString(cps));
        p.setProperty("sampled", Boolean.toString(sampled));
        p.setProperty("target", target);
        Path staged = file.resolveSibling(file.getFileName() + ".tmp");
        try {
            Files.createDirectories(file.getParent());
            try (OutputStream output = Files.newOutputStream(staged)) {
                p.store(output, "SwordBot settings");
            }
            Files.move(staged, file, StandardCopyOption.REPLACE_EXISTING);
        } catch (IOException e) {
            LogManager.getLogger("SwordBot").warn("SwordBot settings could not be saved", e);
        }
    }

    String selectedTarget() { return target.isEmpty() ? CompMcScope.TARGET : target; }

    String description() {
        return model + (sampled ? " sampled" : " greedy") + " | " + cps + " CPS";
    }
}
