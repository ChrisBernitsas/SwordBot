#!/bin/bash
# Builds jars into out/. Install only ONE of them in a client at a time.
#   recorder-only.jar     logs fights, cannot control anything (safe to take to other servers)
#   bot-and-recorder.jar  for your local server
#   recorder-lab.jar      opt-in localhost validation setup, built with --lab
set -e
cd "$(dirname "$0")"
[ -d template ] || git clone https://github.com/lineargraph/Forge1.8.9Template.git template
export JAVA_HOME="$(/usr/libexec/java_home -v 17)"
SRC=template/src/main/java/com/example
mkdir -p "$SRC" out

build() { (cd template && ./gradlew clean build); cp template/build/libs/examplemod-1.0.0.jar "$1"; }

LICENSE=template/src/main/resources/META-INF/PracticeHacker-MIT.txt
rm -f "$LICENSE" "$SRC/PracticeHacker.java" "$SRC/SwordBot.java" "$SRC/BotBrain.java" "$SRC/LocalLab.java" "$SRC/TrainedPolicy.java" "$SRC/RollingClicks.java" "$SRC/TerrainSupport.java" "$SRC/V2Policy.java" "$SRC/V2LiveInput.java" "$SRC/CompMcDuel.java" "$SRC/CompMcMatch.java" "$SRC/CompMcModels.java" "$SRC/CombatHud.java" "$SRC/LocalHudLayout.java" "$SRC/WireRate.java" "$SRC/SwordBotSettings.java"
cp src/Recorder.java src/RecordingEvents.java src/RoundClient.java src/CompMcScope.java "$SRC/"
if [ "${1:-}" = "--lab" ]; then
  cp diagnostics/LocalLab.java "$SRC/"
  trap 'rm -f "$SRC/LocalLab.java"' EXIT
  build out/recorder-lab.jar
else
  if [ "${1:-}" != "--bot-only" ]; then build out/recorder-only.jar; fi
  cp src/*.java "$SRC/"
  mkdir -p "$(dirname "$LICENSE")"
  cp licenses/PracticeHacker-MIT.txt "$LICENSE"
  build "${2:-out/bot-and-recorder.jar}"
fi

echo
echo "Done. Your jars:"
ls "$PWD"/out/*.jar
