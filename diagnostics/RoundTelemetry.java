import java.util.Locale;

import com.google.gson.JsonObject;

/** Counts server-observed combat events. Physical inputs remain in the local recorder. */
final class RoundTelemetry {
    private final int[] players;
    private final RoundKit[] kits;
    private final Side[] stats = {new Side(), new Side()};
    private Side attacking, defending;
    private boolean withinAttack, blocking, sprinting, critical, override, mitigationUnknown;
    private float amount, healthBefore;
    private int armor;

    RoundTelemetry(int human, int bot, RoundKit humanKit, RoundKit botKit) {
        players = new int[] {human, bot};
        kits = new RoundKit[] {humanKit, botKit};
    }

    private Side side(int id) {
        return id == players[0] ? stats[0] : id == players[1] ? stats[1] : null;
    }

    void attack(boolean begin, lf attacker, int target) {
        if (begin) {
            attacking = side(attacker.F());
            defending = side(target);
            withinAttack = attacking != null && defending != null && attacking != defending;
            sprinting = false;
            if (withinAttack) attacking.packets++;
        } else {
            if (withinAttack && sprinting && !attacker.aw()) {
                attacking.sprintClears++;
                attacking.followupPending = true;
                attacking.restartSeen = false;
            }
            withinAttack = false;
        }
    }

    void sprintAction(int player, boolean active) {
        Side side = side(player);
        if (side == null) return;
        if (side.followupPending) {
            if (active && !side.restartSeen) side.sprintRestarts++;
            side.restartSeen = active;
        }
    }

    void damageBegin(lf target, lf source, float raw, float prior) {
        if (!withinAttack || side(target.F()) != defending || side(source.F()) != attacking) return;
        blocking = target.bW();
        armor = target.br();
        healthBefore = target.bn();
        mitigationUnknown = kits[defending == stats[0] ? 0 : 1].protection > 0
                || target.bN() > 0 || target.a(pe.m);
        override = target.Z * 2 > target.aD;
        amount = override ? raw - prior : raw;
        // Same eligibility as mapped EntityPlayer.attackTargetEntityWithCurrentItem.
        critical = source.O > 0 && !source.C && !source.k_() && !source.V()
                && !source.a(pe.q) && source.m == null && source.a(vy.e).e() > 0;
    }

    void damageEnd(lf target, lf source, boolean accepted) {
        if (!withinAttack || side(target.F()) != defending || side(source.F()) != attacking) return;
        if (!accepted) {
            attacking.rejected++;
            return;
        }
        sprinting = source.aw();
        attacking.hits++;
        if (override) attacking.overrides++;
        defending.incomingHits++;
        if (override) {
            defending.incomingOverrides++;
            if (blocking) defending.blockedOverrides++;
        }
        if (sprinting) attacking.sprintHits++;
        if (attacking.followupPending) {
            attacking.eligibleFollowups++;
            if (sprinting && attacking.restartSeen) attacking.successfulResets++;
            attacking.followupPending = false;
            attacking.restartSeen = false;
        }
        if (critical) attacking.criticals++;
        if (blocking) {
            defending.blockedHits++;
            // The random Protection roll is not in a round summary.
            if (mitigationUnknown) {
                defending.unscoredBlocks++;
                return;
            }
            defending.prevented += (amount - (1f + amount) / 2) * (25 - armor) / 25;
            // Compare the observed HP loss with the same accepted damage without sword block.
            float unblocked = Math.min(healthBefore, amount * (25 - armor) / 25);
            float saved = unblocked - (healthBefore - target.bn());
            if (saved > .0001f) {
                defending.mitigatingBlocks++;
                defending.healthSaved += saved;
            }
        }
    }

    void velocity(int receiver, int target, int x, int y, int z) {
        if (!withinAttack || receiver != target || side(receiver) != defending) return;
        defending.velocities++;
        defending.horizontal += Math.hypot(x, z) / 8000.;
        defending.vertical += y / 8000.;
    }

    JsonObject summary() {
        JsonObject result = new JsonObject();
        result.add("human", stats[0].json());
        result.add("bot", stats[1].json());
        return result;
    }

    JsonObject botSummary() { return stats[1].json(); }

    String botChat() {
        Side bot = stats[1];
        if (bot.successfulResets == 0 && bot.mitigatingBlocks == 0) return null;
        if (bot.successfulResets == 0) return botBlockingChat(bot);
        String sprint = "Bot sprint resets into accepted sprint hits: " + bot.successfulResets + ".";
        return bot.mitigatingBlocks == 0 ? sprint : sprint + " " + botBlockingChat(bot);
    }

    private static String botBlockingChat(Side bot) {
        return String.format(Locale.ROOT, "Bot blocked %d damaging hits and saved %.2f HP.",
                bot.mitigatingBlocks, bot.healthSaved);
    }

    private static final class Side {
        int packets, hits, rejected, overrides, criticals, blockedHits, sprintClears, sprintRestarts, velocities;
        int successfulResets, mitigatingBlocks, sprintHits, eligibleFollowups;
        int incomingHits, incomingOverrides, blockedOverrides, unscoredBlocks;
        double prevented, healthSaved, horizontal, vertical;
        boolean followupPending, restartSeen;

        JsonObject json() {
            JsonObject data = new JsonObject();
            data.addProperty("attack_packets", packets);
            data.addProperty("damage_accepted", hits);
            data.addProperty("damage_rejected", rejected);
            data.addProperty("damage_overrides", overrides);
            data.addProperty("critical_signatures", criticals);
            data.addProperty("blocked_hits", blockedHits);
            data.addProperty("incoming_hits", incomingHits);
            data.addProperty("incoming_overrides", incomingOverrides);
            data.addProperty("blocked_overrides", blockedOverrides);
            data.addProperty("unscored_blocks", unscoredBlocks);
            data.addProperty("sprint_hits", sprintHits);
            data.addProperty("eligible_sprint_followups", eligibleFollowups);
            // C0B reports entity state. It carries no input or cause.
            data.addProperty("reset_cause_ambiguous", successfulResets);
            data.addProperty("model_hp_prevented", prevented);
            data.addProperty("mitigating_blocks", mitigatingBlocks);
            data.addProperty("effective_hp_prevented", healthSaved);
            data.addProperty("sprint_resets_into_accepted_hits", successfulResets);
            data.addProperty("attack_sprint_clears", sprintClears);
            data.addProperty("reported_sprint_restarts_after_clear", sprintRestarts);
            data.addProperty("self_velocity_packets", velocities);
            data.addProperty("horizontal_velocity_sum", horizontal);
            data.addProperty("vertical_velocity_sum", vertical);
            return data;
        }
    }
}
