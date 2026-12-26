#!/bin/bash
# Tests that run without Minecraft: bot decision logic and the knockback script.
set -e
cd "$(dirname "$0")"
out="$(mktemp -d)"
javac -d "$out" src/BotBrain.java tests/BrainTest.java src/RecordingEvents.java tests/RecordingEventsTest.java
java -cp "$out" com.example.BrainTest
java -cp "$out" com.example.RecordingEventsTest
python3 -B tests/kbtest.py
