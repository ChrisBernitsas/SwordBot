#!/usr/bin/env bash
set -euo pipefail
cd "$(cd "$(dirname "$0")/.." && pwd)"
usage() {
  echo "Usage: bash scripts/terrain-overnight.sh {preview|launch|status|stop} RUN_DIR" >&2
  exit 2
}
[[ $# == 2 ]] || usage
mode=$1
run=$2
case "$mode" in
  status) exec python3 -B -m learning.terrain_overnight_status "$run" ;;
  stop) [[ -f "$run/config.json" && ! -f "$run/STOP" ]] || {
    echo "Missing run config or stop already requested: $run" >&2
    exit 1
  }
  touch "$run/STOP"
  echo "Graceful stop requested for $run"
  exit ;;
  preview) lead=(); execute=() ;;
  launch) lead=(caffeinate -i); execute=(--execute) ;;
  *) usage ;;
esac
exec ${lead[@]+"${lead[@]}"} ../SwordBot/out/rl-venv/bin/python -B -m learning.resident_league_v2 \
  ../SwordBot-native-tracker/out/sustained-v2-native-overnight-20261230-b "$run" \
  --artifact-root ../SwordBot-native-tracker --library out/wave-terrain-abi12.so \
  --resident-source out/next-combat-stage1 --resident-source-b out/next-combat-stage0 \
  --resident-cuts 245 0 --stage-gate-references out/stage1-overnight-comparison \
  --profile vanilla --terrain-stage 1 --terrain-radius 2 --terrain-limit 1800 \
  --enchanted-kits --p4-script-weight 3 --unbreakable-equipment --synchronize-blocking \
  --width 1536 --length 32 --workers 6 --threads 4 --seed 8847291 \
  --first-gate-seconds 900 --gate-every-seconds 2700 --checkpoint-every 256 \
  --seconds 28800 --decisions 2999998464 ${execute[@]+"${execute[@]}"}
