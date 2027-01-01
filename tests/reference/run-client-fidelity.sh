#!/bin/bash
# Use an existing authorized Minecraft 1.8.9 MCP stable 22 runtime classpath.
set -eu
cd "$(dirname "$0")/../.."
if [ "$#" -lt 1 ] || [ "$#" -gt 2 ]; then
    echo "Usage: bash tests/reference/run-client-fidelity.sh MAPPED_189_CLASSPATH [CAPTURE_MOVEMENT]" >&2
    exit 2
fi
java8="${JAVA8_HOME:-$(/usr/libexec/java_home -v 1.8 -a x86_64)}"
temp="$(mktemp -d)"
trap 'rm -rf "$temp"' EXIT
"$java8/bin/javac" -cp "$1" -d "$temp" tests/reference/ClientFidelityOracle.java
"$java8/bin/java" -cp "$temp:$1" ClientFidelityOracle "${@:2}"
