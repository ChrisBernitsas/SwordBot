package com.example;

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
        System.out.println("ok  private duel scope");
    }
}
