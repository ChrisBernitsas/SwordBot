#!/usr/bin/env bash
set -euo pipefail
cd "$(cd "$(dirname "$0")/.." && pwd)"

if [[ $# -lt 2 || $# -gt 3 ]]; then
  echo "Usage: $0 {preview|launch|monitor|summary|stop} RUN_DIR [RESUME_DIR]" >&2
  exit 2
fi
mode=$1
run=$2
python=../SwordBot/out/rl-venv/bin/python

case "$mode" in
  monitor|summary|stop)
    if [[ $# != 2 ]]; then exit 2; fi
    exec "$python" -B -m learning.elongated_overnight_status "$mode" "$run"
    ;;
  preview|launch) ;;
  *) exit 2 ;;
esac

args=(
  ../SwordBot-native-tracker/out/sustained-v2-native-overnight-20261230-b "$run"
  --artifact-root ../SwordBot-native-tracker --library out/wave-terrain-abi12.so
  --elongated-overnight --profile vanilla --terrain-stage 1 --cps-profile wide
  --terrain-radius 2 --terrain-limit 1800 --enchanted-kits --p4-script-weight 3
  --unbreakable-equipment --synchronize-blocking
  --width 1536 --length 32 --workers 6 --threads 4 --seed 9270239
  --checkpoint-every 64 --profile-every 32 --seconds 28800 --iterations 100000
)
if [[ $# == 3 ]]; then
  "$python" -B -m learning.elongated_overnight_status resumable "$3"
  args+=(--elongated-resume "$3")
else
  args+=(--resident-source out/terrain-cps-wide-p1 --resident-cuts 245 245)
fi
if [[ "$mode" == launch ]]; then args+=(--execute); fi
exec "$python" -B -m learning.resident_league_v2 "${args[@]}"
