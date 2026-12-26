#!/bin/bash
# Tests for bot decisions, recording, and knockback that run without Minecraft.
set -e
cd "$(dirname "$0")"
out="$(mktemp -d)"
javac -d "$out" src/BotBrain.java tests/BrainTest.java src/RecordingEvents.java tests/RecordingEventsTest.java
java -cp "$out" com.example.BrainTest
java -cp "$out" com.example.RecordingEventsTest
python3 -B tests/kbtest.py
python3 -B -m unittest discover -s tests -p test_knockback_physics.py
