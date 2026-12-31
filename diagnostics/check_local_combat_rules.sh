#!/bin/bash
# Verify vanilla and transformed knockback using the locally installed pinned server JAR.
set -eu
cd "$(dirname "$0")/.."
jdk=$(/usr/libexec/java_home -v 1.8 -a x86_64)
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
bash diagnostics/build.sh "$tmp/agent.jar"
classpath="server/server.jar:$tmp/agent.jar:$tmp"
"$jdk/bin/javac" -XDignore.symbol.file -cp "$classpath" -d "$tmp" tests/LocalCombatRulesCheck.java
"$jdk/bin/java" -Xverify:all "-javaagent:$tmp/agent.jar=$tmp/unused.jsonl" \
    -cp "$classpath" LocalCombatRulesCheck .1
"$jdk/bin/java" -Xverify:all "-javaagent:$tmp/agent.jar=$tmp/unused.jsonl" \
    -Dswordbot.combat.rules=0.4000000059604645,0.4000000059604645,0.5,0.07,0.4000000059604645,1,2,9 \
    -cp "$classpath" LocalCombatRulesCheck .2
