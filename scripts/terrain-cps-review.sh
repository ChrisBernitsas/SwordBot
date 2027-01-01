#!/usr/bin/env bash
set -euo pipefail
cd "$(cd "$(dirname "$0")/.." && pwd)"
if [[ $# != 3 ]]; then
  echo "Usage: $0 LEGACY_RUN WIDE_RUN REVIEW_DIR" >&2
  exit 2
fi
python=../SwordBot/out/rl-venv/bin/python
args=()
for variant in legacy wide; do
  if [[ "$variant" == legacy ]]; then run=$1; else run=$2; fi
  tail -1 "$run/progress.jsonl" | "$python" -B -c \
    'import json, sys; row = json.load(sys.stdin); assert row["kind"] == "finished" and row["matched"] and row["iteration"] == 245'
  for lineage in A B; do
    args+=(--candidate "$run" "$lineage-$variant-mid" 128 --candidate "$run" "$lineage-$variant-end" 245)
  done
done
"$python" -B -m learning.terrain_edge_comparison "$1" "$3" \
  --cut A-start 0 --cut B-start 0 "${args[@]}" \
  --seed 215701000 --pairs 24 --workers 8 --cps-panel --cps-terrain-only --skip-probes
"$python" -B -m learning.terrain_pilot_report "$3" --cps-only --cps-runs "$1" "$2"
