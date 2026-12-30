import com.google.gson.JsonObject;

/** Unenchanted Survival loadouts. Armor array follows the vanilla inventory order. */
final class RoundKit {
    static final RoundKit FULL_DIAMOND = new RoundKit("diamond", "diamond", 20, 276,
            "diamond_boots", "diamond_leggings", "diamond_chestplate", "diamond_helmet");

    final String name, sword;
    final int armorPoints, weaponId;
    final String[] armor;

    private RoundKit(String name, String sword, int armorPoints, int weaponId, String... armor) {
        this.name = name;
        this.sword = sword;
        this.armorPoints = armorPoints;
        this.weaponId = weaponId;
        this.armor = armor;
    }

    static RoundKit parse(String name) {
        if ("diamond".equals(name)) return FULL_DIAMOND;
        if (!name.matches("(leather|chain|iron|diamond)-(leather|chain|iron|diamond)-(wood|stone|iron|diamond)")) {
            throw new IllegalArgumentException("Choose diamond or legs-boots-sword, e.g. iron-iron-stone or diamond-diamond-iron.");
        }
        String[] parts = name.split("-");
        String legs = parts[0], boots = parts[1], sword = parts[2];
        int legPoints = "leather".equals(legs) ? 2 : "chain".equals(legs) ? 4 : "iron".equals(legs) ? 5 : 6;
        int bootPoints = "diamond".equals(boots) ? 3 : "iron".equals(boots) ? 2 : 1;
        int weaponId = "wood".equals(sword) ? 268 : "stone".equals(sword) ? 272 : "iron".equals(sword) ? 267 : 276;
        return new RoundKit(name, sword.equals("wood") ? "wooden" : sword, 4 + legPoints + bootPoints, weaponId,
                armorItem(boots, "boots"), armorItem(legs, "leggings"), "leather_chestplate", "leather_helmet");
    }

    private static String armorItem(String material, String slot) {
        return ("chain".equals(material) ? "chainmail" : material) + "_" + slot;
    }

    JsonObject details() {
        JsonObject kit = new JsonObject();
        kit.addProperty("name", name);
        kit.addProperty("armor_points", armorPoints);
        kit.addProperty("weapon_id", weaponId);
        return kit;
    }
}
