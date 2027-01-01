#!/usr/bin/env bash
set -euo pipefail
cd "$(cd "$(dirname "$0")/.." && pwd)"

if [[ $# != 2 ]]; then
  echo "Usage: $0 {preview|launch|status|stop|review|summary} RUN_DIR" >&2
  exit 2
fi

mode=$1
run=$2
python=../SwordBot/out/rl-venv/bin/python
source_run=out/terrain-cps-wide-p1
legacy=out/terrain-cps-legacy-p1
original=out/terrain-edge-contested-p1
review() {
  local cut
  cut=$("$python" -B -m learning.terrain_cps_continuation checkpoint "$run")
  "$python" -B -m learning.terrain_edge_comparison "$run" "$run/development" \
    --cut A-start 0 --cut B-start 0 \
    --cut A-next-end "$cut" --cut B-next-end "$cut" \
    --candidate "$original" A-bridge-reference 245 \
    --candidate "$legacy" B-legacy-end 245 \
    --seed 215918000 --pairs 24 --workers 8 --cps-panel --cps-terrain-only --wide-ledges
  "$python" -B -m learning.terrain_pilot_report "$run/development" --cps-only --cps-continuation
  "$python" -B -m learning.terrain_cps_continuation assess "$run"
}

case "$mode" in
  status|summary) exec "$python" -B -m learning.terrain_cps_continuation "$mode" "$run" ;;
  stop)
    if [[ ! -f "$run/config.json" ]]; then
      echo "Trainer has not initialized at $run. Check the launch log." >&2
      exit 1
    fi
    if "$python" -B -m learning.terrain_cps_continuation checkpoint "$run" >/dev/null 2>&1; then
      echo "Trainer already finished. The final checkpoint is saved."
    else
      touch "$run/STOP"
      echo "Graceful stop requested for $run."
    fi
    exit ;;
  review) review; exit ;;
  preview|launch) ;;
  *) exit 2 ;;
esac

for file in "$source_run" "$legacy" "$original"; do
  "$python" -B -m learning.terrain_cps_continuation checkpoint "$file" >/dev/null
done
args=(
  ../SwordBot-native-tracker/out/sustained-v2-native-overnight-20261230-b "$run"
  --artifact-root ../SwordBot-native-tracker --library out/wave-terrain-abi12.so
  --resident-source "$source_run" --resident-cuts 245 245 --profile vanilla
  --terrain-stage 1 --terrain-stage-b 2 --edge-mix contested --cps-profile wide
  --terrain-radius 2 --terrain-limit 1800 --enchanted-kits --p4-script-weight 3
  --unbreakable-equipment --synchronize-blocking
  --width 1536 --length 32 --workers 6 --threads 4 --seed 9270211
  --eval-every 192 --eval-pairs 2 --eval-seed 215901000 --checkpoint-every 64
  --profile-every 32 --seconds 4200 --decisions 30001152
)
if [[ "$mode" == preview ]]; then
  exec "$python" -B -m learning.resident_league_v2 "${args[@]}"
fi
"$python" -B -m learning.resident_league_v2 "${args[@]}" --execute
if [[ ! -e "$run/STOP" ]]; then
  review
fi
