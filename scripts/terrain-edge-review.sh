#!/usr/bin/env bash
set -euo pipefail
cd "$(cd "$(dirname "$0")/.." && pwd)"
if [[ $# != 1 ]]; then
  echo "Usage: $0 REVIEW_DIR" >&2
  exit 2
fi
args=()
for arm in control centered contested; do
  run="out/terrain-edge-$arm-p1"
  tail -1 "$run/progress.jsonl" | ../SwordBot/out/rl-venv/bin/python -B -c \
    'import json, sys; row = json.load(sys.stdin); assert row["kind"] == "finished" and row["matched"] and row["iteration"] == 245'
  for side in A B; do
    args+=(--candidate "$run" "$side-$arm-mid" 128 --candidate "$run" "$side-$arm-end" 245)
  done
done
exec ../SwordBot/out/rl-venv/bin/python -B -m learning.terrain_edge_comparison \
  out/terrain-edge-control-p1 "$1" --cut A-start 0 --cut B-start 0 \
  --seed 215402000 --pairs 24 --workers 8 "${args[@]}"
