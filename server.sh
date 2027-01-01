#!/bin/bash
# Sets up (first run) and starts a local 1.8.9 flat-world server.
set -e
cd "$(dirname "$0")"
mkdir -p server && cd server
if [ ! -f server.jar ]; then
  curl -L -o server.jar https://launcher.mojang.com/v1/objects/b58b2ceb36e01bcd8dbf49c8fb66c55a9f0676cd/server.jar
  echo "b58b2ceb36e01bcd8dbf49c8fb66c55a9f0676cd  server.jar" | shasum -c -
fi
if [ ! -f eula.txt ]; then
  read -p "Read https://aka.ms/MinecraftEULA . Type yes if you accept it: " answer
  [ "$answer" = "yes" ] || exit 1
  echo "eula=true" > eula.txt
fi
if [ ! -f server.properties ]; then
cat > server.properties <<PROPS
server-ip=127.0.0.1
server-port=25565
online-mode=true
level-type=FLAT
generate-structures=false
difficulty=1
gamemode=0
pvp=true
spawn-protection=0
spawn-monsters=false
spawn-animals=false
spawn-npcs=false
PROPS
fi
trace=()
world=()
if [ "${1:-}" = "--duel-trace" ] && [ "${2:-}" = "--isolated-world" ]; then
  work_world="$(mktemp -d ./swordbot-lab.XXXXXXXX)"
  world=(--world "${work_world#./}")
fi
if [ "${1:-}" = "--fixed-rounds" ]; then
  if ! [[ "$2" =~ ^[A-Za-z0-9_]{1,16}$ && "$3" =~ ^[A-Za-z0-9_]{1,16}$ ]] ||
     { [ "$#" -ne 3 ] && { [ "$#" -ne 4 ] || [ "$4" != "--isolated-world" ]; }; }; then
    echo "Usage: bash server.sh --fixed-rounds HUMAN_ACCOUNT BOT_ACCOUNT [--isolated-world]" >&2
    exit 1
  fi
  trace=("-Dswordbot.rounds.human=$2" "-Dswordbot.rounds.bot=$3")
  if [ "${4:-}" = "--isolated-world" ]; then
    work_world="$(mktemp -d ./swordbot-lab.XXXXXXXX)"
    world=(--world "${work_world#./}")
  fi
fi
if [ "${1:-}" = "--duel-trace" ] || [ "${1:-}" = "--fixed-rounds" ]; then
  if ! grep -qx 'server-ip=127.0.0.1' server.properties; then
    echo "Duel diagnostics require server-ip=127.0.0.1." >&2
    exit 1
  fi
  if [ -n "${SWORDBOT_LOCAL_COMBAT_RULES:-}" ]; then
    trace+=("-Dswordbot.combat.rules=$SWORDBOT_LOCAL_COMBAT_RULES")
  fi
  mkdir -p ../recordings
  dir="$(mktemp -d ../recordings/duel.XXXXXXXX)"
  bash ../diagnostics/build.sh "$dir/duel-trace-agent.jar"
  trace+=("-javaagent:$dir/duel-trace-agent.jar=$dir/server.jsonl")
  echo "Recording authoritative duel events to $dir/server.jsonl"
fi
"$(/usr/libexec/java_home -v 1.8)/bin/java" -Xmx2G "${trace[@]}" -jar server.jar nogui "${world[@]}"
