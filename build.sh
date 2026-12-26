#!/bin/bash
# Builds two jars into out/. Install only ONE of them in a client at a time.
#   recorder-only.jar     logs fights, cannot control anything (safe to take to other servers)
#   bot-and-recorder.jar  for your local server
set -e
cd "$(dirname "$0")"
[ -d template ] || git clone https://github.com/lineargraph/Forge1.8.9Template.git template
export JAVA_HOME="$(/usr/libexec/java_home -v 17)"
SRC=template/src/main/java/com/example
mkdir -p "$SRC" out

build() { (cd template && ./gradlew clean build); cp template/build/libs/examplemod-1.0.0.jar "out/$1"; }

rm -f "$SRC/SwordBot.java" "$SRC/BotBrain.java"
cp src/Recorder.java src/RecordingEvents.java "$SRC/"
build recorder-only.jar
cp src/*.java "$SRC/"
build bot-and-recorder.jar

echo
echo "Done. Your jars:"
ls "$PWD"/out/*.jar
