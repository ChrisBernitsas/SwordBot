package com.example;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

final class CompMcModels {
    static final class Row {
        final String id;
        final String title;

        Row(String id, String title) {
            this.id = id;
            this.title = title;
        }
    }

    static final List<Row> ROWS = load();

    private static final java.util.Properties HASHES = checkpointHashes();

    private static java.util.Properties checkpointHashes() {
        java.util.Properties hashes = new java.util.Properties();
        try (InputStream input = CompMcModels.class.getResourceAsStream("/assets/swordbot/checkpoint-hashes.properties")) {
            if (input != null) hashes.load(input);
        } catch (IOException error) {
            throw new IllegalStateException("Cannot read bundled checkpoint hashes", error);
        }
        return hashes;
    }

    static String checkpointHash(String model) { return HASHES.getProperty(model); }

    static Row find(String id) {
        for (Row row : ROWS) if (id.equals(row.id)) return row;
        return null;
    }

    private static List<Row> load() {
        InputStream resource = CompMcModels.class.getResourceAsStream("/assets/swordbot/compmc-models.tsv");
        if (resource == null) return Collections.emptyList();
        List<Row> rows = new ArrayList<>();
        try (BufferedReader reader = new BufferedReader(new InputStreamReader(resource, StandardCharsets.UTF_8))) {
            String category = "";
            for (String line; (line = reader.readLine()) != null;) {
                String[] fields = line.split("\t", -1);
                if (fields.length != 3 || !fields[0].matches("[A-Za-z0-9-]+"))
                    throw new IOException("Invalid CompMC catalog entry: " + line);
                if (!category.equals(fields[1])) {
                    category = fields[1];
                    rows.add(new Row(null, category));
                }
                rows.add(new Row(fields[0], fields[2]));
            }
        } catch (IOException e) {
            throw new IllegalStateException("Could not read CompMC model catalog", e);
        }
        return Collections.unmodifiableList(rows);
    }
}
