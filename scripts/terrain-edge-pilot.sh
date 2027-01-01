#!/usr/bin/env bash
set -euo pipefail
cd "$(cd "$(dirname "$0")/.." && pwd)"
if [[ $# != 3 && $# != 4 ]]; then
  echo "Usage: bash scripts/terrain-edge-pilot.sh {preview|launch} {control|centered|contested} RUN_DIR [MATCHED_SEED]" >&2
  exit 2
fi
case "$1" in
  preview) run_flags=() ;;
  launch) run_flags=(--execute) ;;
  *) exit 2 ;;
esac
case "$2" in
  control) mix_flags=() ;;
  centered|contested) mix_flags=(--edge-mix "$2") ;;
  *) exit 2 ;;
esac
seed=${4:-9270131}
exec ../SwordBot/out/rl-venv/bin/python -B -m learning.resident_league_v2 \
  ../SwordBot-native-tracker/out/sustained-v2-native-overnight-20261230-b "$3" \
  --artifact-root ../SwordBot-native-tracker --library out/wave-terrain-abi12.so \
  --resident-source out/terrain-overnight-20270101-024123 --resident-cuts 9683 5062 \
  --profile vanilla --terrain-stage 1 --terrain-radius 2 --terrain-limit 1800 \
  --enchanted-kits --p4-script-weight 3 --unbreakable-equipment --synchronize-blocking \
  --width 1536 --length 32 --workers 6 --threads 4 --seed "$seed" \
  --eval-every 1024 --eval-pairs 1 --eval-seed 2143581111 --checkpoint-every 64 \
  --seconds 1800 --decisions 12042240 ${mix_flags[@]+"${mix_flags[@]}"} ${run_flags[@]+"${run_flags[@]}"}
