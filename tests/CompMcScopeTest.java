package com.example;

import java.util.Arrays;
import java.util.List;
import java.util.function.Function;

public final class CompMcScopeTest {
    public static void main(String[] args) {
        for (String address : new String[] {"compmc.net", "CompMC.net:25565"}) {
            if (!CompMcScope.server(address)) throw new AssertionError(address);
        }
        for (String address : new String[] {null, "localhost", "127.0.0.1", "play.compmc.net",
                "compmc.net.example", "compmc.net:25566", "compmc.net@elsewhere.net"}) {
            if (CompMcScope.server(address)) throw new AssertionError(address);
        }
        if (!"KDK0".equals(CompMcScope.TARGET)) throw new AssertionError("Unexpected duel permission scope");
        String own = "LocalPlayer", target = "kdk0";
        List<String> sharedArena = Arrays.asList("Spectator", own, "OtherFighter", "KDKO", target, "AnotherSpectator");
        if (CompMcScope.findOpponent(sharedArena, own, Function.identity(), CompMcScope.TARGET) != target)
            throw new AssertionError("Loaded bystanders changed the pinned opponent");
        assertRefused(Arrays.asList(own, "KDKO", "Spectator"), own, "not loaded");
        assertRefused(Arrays.asList(own, target, "KDK0"), own, "More than one");
        assertRefused(Arrays.asList(target, "Spectator"), target, "not loaded");
        if (!CompMcScope.withinArmRange(10_000) || CompMcScope.withinArmRange(10_000.01))
            throw new AssertionError("100-block arming boundary");
        if (!CompMcScope.mayAttack(true, target, target)
                || CompMcScope.mayAttack(false, null, target)
                || CompMcScope.mayAttack(false, target, target)
                || CompMcScope.mayAttack(true, new String(target), target))
            throw new AssertionError("Attack requires the current entity pick to be the pinned target");
        if (!"KDK0".equals(CompMcScope.targetName(" kDk0 ")) || !CompMcScope.targetName("").isEmpty()
                || !"TheRealAdbox".equals(CompMcScope.targetName(" TheRealAdbox ")))
            throw new AssertionError("Target normalization");
        String adbox = "theRealAdbox";
        if (CompMcScope.findOpponent(Arrays.asList(target, adbox, own), own, Function.identity(), "TheRealAdbox") != adbox)
            throw new AssertionError("Target must follow the configured username");
        try {
            CompMcScope.targetName("Other Fighter");
            throw new AssertionError("Invalid username should be rejected");
        } catch (IllegalArgumentException expected) { }
        checkMatch();
        System.out.println("ok  private duel scope, arming boundary, entity-only attack and mode-independent lifecycle");
    }

    private static void checkMatch() {
        CompMcMatch match = new CompMcMatch();
        Object lobby = new Object(), arena = new Object();
        String own = "LocalPlayer";
        String announcement = "§6Top Bridge Duel\n GAME STARTED!\n Opponent: KDK0 (20ms)";
        match.receive(announcement, 1, lobby, own);
        if (match.active(lobby)) throw new AssertionError("Matchmaking banner armed outside a private duel");

        match.receive("[Member] KDK0 accepted! Starting duel on Antenna...", 2, lobby, own);
        match.worldChanged(arena);
        match.receive(announcement.replace("KDK0", "KDKO"), 3, arena, own);
        match.receive(announcement, 4, arena, own);
        if (match.active(arena)) throw new AssertionError("Unexpected opponent should consume acceptance");

        match.receive("Starting duel vs [Member] KDK0 on Antenna...", 5, lobby, own);
        match.receive("[Coal] KDK0: Opponent: KDK0 (20ms)", 6, arena, own);
        if (match.active(arena)) throw new AssertionError("Player chat is not an opponent announcement");
        match.receive("Opponent: [Member] KDK0", 8, arena, own);
        if (!match.active(arena) || match.active(lobby)) throw new AssertionError("Expected approved arena only");
        long beforeDeath = match.generation();
        match.receive("LocalPlayer was knocked into the void by KDK0.", 9, arena, own);
        if (!match.active(arena) || !match.recentDeath(9) || match.generation() == beforeDeath)
            throw new AssertionError("Death should invalidate the active controller while keeping the match");
        if (match.recentDeath(3_000_000_010L) || !match.active(arena))
            throw new AssertionError("A same-world round pause must expire without losing match confirmation");
        match.receiveTitle("§cDEFEAT!");
        if (match.active(arena) || !"loss".equals(match.outcome()))
            throw new AssertionError("A result title should end match permission and preserve outcome");

        match.receive("Starting duel vs [Member] KDK0 on Antenna...", 11, lobby, own);
        match.receive(announcement, 12, arena, own);
        match.sentChat("/lobby");
        if (match.active(arena)) throw new AssertionError("Lobby command should end match permission");
        match.receive("Starting duel vs [Member] KDK0 on Antenna...", 13, lobby, own);
        match.receive(announcement, 14, arena, own);
        match.worldChanged(lobby);
        if (match.active(arena)) throw new AssertionError("World change should end match permission");
        match.receive("Starting duel vs [Member] KDK0 on Antenna...", 15, lobby, own);
        match.receive(announcement, 46_000_000_000L, arena, own);
        if (match.active(arena)) throw new AssertionError("Expired private invitation");

        match.receive("Starting duel vs KDK0 on Antenna...", 47_000_000_000L, lobby, own);
        match.select("TheRealAdbox");
        match.receive("Opponent: TheRealAdbox", 47_000_000_001L, arena, own);
        if (match.active(arena)) throw new AssertionError("Target change reused another player's invitation");
        match.receive("Starting duel vs [Member] TheRealAdbox on Antenna...", 48_000_000_000L, lobby, own);
        match.receive("Opponent: therealadbox (20ms)", 48_000_000_001L, arena, own);
        if (!match.active(arena)) throw new AssertionError("Configured opponent was not verified");
        match.receive("TheRealAdbox was killed by LocalPlayer.", 48_000_000_002L, arena, own);
        if (!match.recentDeath(48_000_000_002L) || !"win".equals(match.outcome())) throw new AssertionError("Configured opponent death was not detected");
        match.select("KDK0");
        if (match.active(arena)) throw new AssertionError("Target change retained match authorization");
    }

    private static void assertRefused(List<String> players, String own, String reason) {
        try {
            CompMcScope.findOpponent(players, own, Function.identity(), CompMcScope.TARGET);
            throw new AssertionError("Expected activation failure");
        } catch (IllegalStateException error) {
            if (!error.getMessage().contains(reason)) throw new AssertionError(error);
        }
    }
}
