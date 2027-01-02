#!/bin/bash
# Tests for bot decisions, recording, and physics that run without Minecraft.
set -e
cd "$(dirname "$0")"
out="$(mktemp -d)"
javac -d "$out" src/BotBrain.java tests/BrainTest.java src/PracticeHacker.java tests/PracticeHackerFixture.java src/RecordingEvents.java tests/RecordingEventsTest.java src/CompressedRecording.java src/TerrainSectionEncoding.java tests/UnifiedRecordingTest.java src/RollingClicks.java src/WireRate.java tests/WireRateTest.java src/TerrainSupport.java src/V2Policy.java tests/V2PolicyFixture.java tests/TerrainSupportFixture.java src/CompMcScope.java src/CompMcMatch.java tests/CompMcScopeTest.java
java -cp "$out" com.example.BrainTest
java -cp "$out" com.example.RecordingEventsTest
java -cp "$out" com.example.UnifiedRecordingTest
java -cp "$out" com.example.WireRateTest
java -cp "$out" com.example.CompMcScopeTest
python3 -B tests/kbtest.py
SWORDBOT_JAVA_TEST_CLASSES="$out" python3 -B -m unittest discover -s tests -p 'test_*_physics.py'
