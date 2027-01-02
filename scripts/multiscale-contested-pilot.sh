#!/usr/bin/env bash
set -euo pipefail
cd "$(cd "$(dirname "$0")/.." && pwd)"
[[ $# == 3 ]] || { echo "Usage: $0 {preview|launch} {control|contested} OUTPUT" >&2; exit 2; }
flags=()
case "$1" in preview) ;; launch) flags+=(--execute);; *) exit 2;; esac
case "$2" in control) ;; contested) flags+=(--varied-contested);; *) exit 2;; esac
exec ../SwordBot/out/rl-venv/bin/python -B -m learning.resident_league_v2 \
  ../SwordBot-native-tracker/out/sustained-v2-native-overnight-20261230-b "$3" \
  --artifact-root ../SwordBot-native-tracker --library out/wave-multiscale-abi12.so \
  --resident-source out/multiscale-overnight-20270102-042602 --resident-cuts 2147 611 \
  --elongated-overnight --multiscale-terrain --profile vanilla --terrain-stage 1 --cps-profile wide \
  --terrain-radius 2 --terrain-limit 1800 --enchanted-kits --p4-script-weight 3 \
  --unbreakable-equipment --synchronize-blocking --width 1536 --length 32 --workers 6 --threads 4 \
  --seed 17352847 --checkpoint-every 64 --profile-every 32 --seconds 2400 --decisions 12042240 \
  ${flags[@]+"${flags[@]}"}
