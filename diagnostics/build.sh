#!/bin/bash
# Build the opt-in diagnostics agent against the pinned local vanilla JAR.
set -eu
cd "$(dirname "$0")/.."
jar_path=server/server.jar
expected=b58b2ceb36e01bcd8dbf49c8fb66c55a9f0676cd
if [ "$(shasum -a 1 "$jar_path" | cut -d ' ' -f 1)" != "$expected" ]; then
    echo "Diagnostics require the vanilla Minecraft 1.8.9 server JAR from server.sh." >&2
    exit 1
fi
jdk=$(/usr/libexec/java_home -v 1.8 -a x86_64)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/classes" out
"$jdk/bin/javac" -XDignore.symbol.file -cp "$jar_path" -d "$tmp/classes" \
    src/RecordingEvents.java diagnostics/DuelTraceAgent.java diagnostics/DuelTrace.java diagnostics/DuelRounds.java diagnostics/RoundLatency.java diagnostics/RoundKit.java diagnostics/RoundTelemetry.java
printf 'Premain-Class: DuelTraceAgent\n' > "$tmp/manifest"
"$jdk/bin/jar" cfm out/duel-trace-agent.jar "$tmp/manifest" -C "$tmp/classes" .
