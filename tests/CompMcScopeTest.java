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
        if (CompMcScope.findOpponent(sharedArena, own, Function.identity()) != target)
            throw new AssertionError("Loaded bystanders changed the pinned opponent");
        assertRefused(Arrays.asList(own, "KDKO", "Spectator"), own, "not loaded");
        assertRefused(Arrays.asList(own, target, "KDK0"), own, "More than one");
        assertRefused(Arrays.asList(target, "Spectator"), target, "not loaded");
        if (!CompMcScope.withinArmRange(10_000) || CompMcScope.withinArmRange(10_000.01))
            throw new AssertionError("100-block arming boundary");
        checkMatch();
        System.out.println("ok  private duel scope, 100-block arming boundary and Top Fight lifecycle");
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
        match.receive("[Coal] KDK0: Top Bridge Duel", 6, arena, own);
        match.receive("GAME STARTED!\nOpponent: KDK0 (20ms)", 7, arena, own);
        if (match.active(arena)) throw new AssertionError("Unconfirmed arena header");
        match.receive(announcement, 8, arena, own);
        if (!match.active(arena) || match.active(lobby)) throw new AssertionError("Expected approved arena only");
        long beforeDeath = match.generation();
        match.receive("LocalPlayer fell into the void.", 9, arena, own);
        if (!match.active(arena) || match.generation() == beforeDeath)
            throw new AssertionError("Death should invalidate the active controller while keeping the match");
        match.receive("§cDEFEAT", 10, arena, own);
        if (match.active(arena)) throw new AssertionError("Result should end match permission");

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
    }

    private static void assertRefused(List<String> players, String own, String reason) {
        try {
            CompMcScope.findOpponent(players, own, Function.identity());
            throw new AssertionError("Expected activation failure");
        } catch (IllegalStateException error) {
            if (!error.getMessage().contains(reason)) throw new AssertionError(error);
        }
    }
}
