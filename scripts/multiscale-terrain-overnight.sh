#!/usr/bin/env bash
set -euo pipefail
cd "$(cd "$(dirname "$0")/.." && pwd)"
if [[ $# -lt 2 || $# -gt 3 ]]; then
  echo "Usage: $0 {preview|launch|monitor|summary|stop|pilot-preview|pilot-launch} RUN_DIR [RESUME_DIR]" >&2
  exit 2
fi
mode=$1
run=$2
python=../SwordBot/out/rl-venv/bin/python
library=out/wave-multiscale-abi12.so

case "$mode" in
  monitor|summary|stop)
    [[ $# == 2 ]] || exit 2
    exec "$python" -B -m learning.elongated_overnight_status "$mode" "$run"
    ;;
  preview|launch|pilot-preview|pilot-launch) ;;
  *) exit 2 ;;
esac

args=(
  ../SwordBot-native-tracker/out/sustained-v2-native-overnight-20261230-b "$run"
  --artifact-root ../SwordBot-native-tracker --library "$library"
  --elongated-overnight --profile vanilla --terrain-stage 1 --cps-profile wide
  --terrain-radius 2 --terrain-limit 1800 --enchanted-kits --p4-script-weight 3
  --unbreakable-equipment --synchronize-blocking
  --width 1536 --length 32 --workers 6 --threads 4 --seed 9270239
  --checkpoint-every 64 --profile-every 32 --seconds 28800 --iterations 100000
)
if [[ "$mode" == pilot-* ]]; then
  # A single root contains the paired original and multiscale runs.
  [[ $# == 2 ]] || exit 2
  args+=(--resident-source ../SwordBot-terrain-fall/out/terrain-cps-wide-p1 --resident-cuts 245 245
         --decisions 1572864 --seconds 3600 --checkpoint-every 16 --profile-every 8)
  if [[ "$mode" == pilot-launch ]]; then
    args+=(--execute)
    mkdir "$run"
  fi
  for arm in control multiscale; do
    args[1]="$run/$arm"
    arm_args=("${args[@]}")
    if [[ "$arm" == multiscale ]]; then arm_args+=(--multiscale-terrain); fi
    "$python" -B -m learning.resident_league_v2 "${arm_args[@]}"
    if [[ "$mode" == pilot-launch ]]; then
      "$python" -B - "$run/$arm" <<'PYTHON'
import json
import sys
from pathlib import Path

run = Path(sys.argv[1])
with (run / "progress.jsonl").open() as stream:
    last = list(stream)[-1]
if (last["kind"] != "finished" or not last["matched"]
        or not (run / "gates" / "round-00032" / "metrics.json").is_file()):
    raise SystemExit(f"Pilot arm did not finish its matched budget and review: {run}")
PYTHON
    fi
  done
  exit
fi

args+=(--multiscale-terrain)
if [[ $# == 3 ]]; then
  "$python" -B -m learning.elongated_overnight_status resumable "$3"
  args+=(--elongated-resume "$3")
else
  args+=(--resident-source ../SwordBot-terrain-fall/out/terrain-cps-wide-p1 --resident-cuts 245 245)
fi
if [[ "$mode" == launch ]]; then args+=(--execute); fi
exec "$python" -B -m learning.resident_league_v2 "${args[@]}"
