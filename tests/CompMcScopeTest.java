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
        System.out.println("ok  private duel scope, shared world and ambiguous or missing target");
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
