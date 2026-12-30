import com.google.gson.JsonObject;

/** Survival loadouts. Armor array follows the vanilla inventory order. */
final class RoundKit {
    static final RoundKit FULL_DIAMOND = new RoundKit("diamond", "diamond", 20, 276,
            false, "diamond_boots", "diamond_leggings", "diamond_chestplate", "diamond_helmet");
    static final RoundKit BEDWARS = bedwars("bedwars", "iron", "iron", "wood");

    final String name, sword;
    final int armorPoints, weaponId;
    final String[] armor;
    final boolean permanentLeather;

    private RoundKit(String name, String sword, int armorPoints, int weaponId, boolean permanentLeather, String... armor) {
        this.name = name;
        this.sword = sword;
        this.armorPoints = armorPoints;
        this.weaponId = weaponId;
        this.armor = armor;
        this.permanentLeather = permanentLeather;
    }

    static RoundKit parse(String name) {
        if ("bedwars".equals(name)) return BEDWARS;
        if ("diamond".equals(name)) return FULL_DIAMOND;
        String material = "(leather|chain|iron|diamond)";
        if (!name.matches(material + "(-" + material + ")?-(wood|stone|iron|diamond)")) {
            throw new IllegalArgumentException("Choose armor-sword (e.g. iron-wood), legs-boots-sword, bedwars or diamond.");
        }
        String[] parts = name.split("-");
        return bedwars(name, parts[0], parts.length == 2 ? parts[0] : parts[1], parts[parts.length - 1]);
    }

    private static RoundKit bedwars(String name, String legs, String boots, String sword) {
        int legPoints = "leather".equals(legs) ? 2 : "chain".equals(legs) ? 4 : "iron".equals(legs) ? 5 : 6;
        int bootPoints = "diamond".equals(boots) ? 3 : "iron".equals(boots) ? 2 : 1;
        int weaponId = "wood".equals(sword) ? 268 : "stone".equals(sword) ? 272 : "iron".equals(sword) ? 267 : 276;
        return new RoundKit(name, sword.equals("wood") ? "wooden" : sword, 4 + legPoints + bootPoints, weaponId, true,
                armorItem(boots, "boots"), armorItem(legs, "leggings"), "leather_chestplate", "leather_helmet");
    }

    private static String armorItem(String material, String slot) {
        return ("chain".equals(material) ? "chainmail" : material) + "_" + slot;
    }

    zx armorStack(int slot) {
        zx stack = new zx(zw.d("minecraft:" + armor[slot]));
        if (permanentLeather && slot >= 2) {
            dn tag = new dn();
            tag.a("Unbreakable", true);
            stack.d(tag);
            if (slot == 3) stack.a(aci.b("minecraft:aqua_affinity"), 1);
        }
        return stack;
    }

    JsonObject details() {
        JsonObject kit = new JsonObject();
        kit.addProperty("name", name);
        kit.addProperty("armor_points", armorPoints);
        kit.addProperty("weapon_id", weaponId);
        kit.addProperty("permanent_leather", permanentLeather);
        kit.addProperty("helmet_aqua_affinity", permanentLeather ? 1 : 0);
        return kit;
    }
}
