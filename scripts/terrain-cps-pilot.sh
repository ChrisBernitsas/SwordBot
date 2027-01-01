#!/usr/bin/env bash
set -euo pipefail
cd "$(cd "$(dirname "$0")/.." && pwd)"
if [[ $# != 8 ]]; then
  echo "Usage: $0 {preview|launch} {legacy|wide} RUN_DIR A_ARM A_CUT B_ARM B_CUT SEED" >&2
  exit 2
fi
case "$1" in
  preview) run_flags=() ;;
  launch) run_flags=(--execute) ;;
  *) exit 2 ;;
esac
case "$2" in legacy|wide) ;; *) exit 2 ;; esac
case "$4" in
  control) mix_flags=() ;;
  centered|contested) mix_flags=(--edge-mix "$4") ;;
  *) exit 2 ;;
esac
case "$6" in control|centered|contested) ;; *) exit 2 ;; esac
source_flags=(--resident-source "out/terrain-edge-$4-p1")
if [[ "$4" != "$6" ]]; then
  source_flags+=(--resident-source-b "out/terrain-edge-$6-p1")
fi
exec ../SwordBot/out/rl-venv/bin/python -B -m learning.resident_league_v2 \
  ../SwordBot-native-tracker/out/sustained-v2-native-overnight-20261230-b "$3" \
  --artifact-root ../SwordBot-native-tracker --library out/wave-terrain-abi12.so \
  "${source_flags[@]}" --resident-cuts "$5" "$7" \
  --profile vanilla --terrain-stage 1 --terrain-radius 2 --terrain-limit 1800 \
  --edge-mix-b "$6" --cps-profile "$2" \
  --enchanted-kits --p4-script-weight 3 --unbreakable-equipment --synchronize-blocking \
  --width 1536 --length 32 --workers 6 --threads 4 --seed "$8" \
  --eval-every 1024 --eval-pairs 1 --eval-seed 2143581111 --checkpoint-every 64 \
  --seconds 1800 --decisions 12042240 ${mix_flags[@]+"${mix_flags[@]}"} ${run_flags[@]+"${run_flags[@]}"}
