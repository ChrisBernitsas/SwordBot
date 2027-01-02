#!/usr/bin/env bash
# Deploy frozen review exports for managed localhost or authorized private duels.
set -euo pipefail
cd "$(cd "$(dirname "$0")/.." && pwd)"
python=../SwordBot/out/rl-venv/bin/python
models=${SWORDBOT_MULTISCALE_MODELS:-out/multiscale-review-screen}
a_mid=${SWORDBOT_MULTISCALE_A_MID:-A-2147}
case "${1:-}" in
  server-only)
    [[ $# == 3 ]] || { echo "Usage: $0 server-only HUMAN_ACCOUNT BOT_ACCOUNT" >&2; exit 2; }
    exec "$python" -B -m diagnostics.fixed_duel --server-only --isolated-world --rounds "$2" "$3" \
      --terrain-models "$models/$a_mid.pt" "$models/A-3683.pt" "$models/B-low245.pt" "$models/B-611.pt"
    ;;
  compmc-build|compmc-install)
    [[ $# == 1 ]] || exit 2
    flags=()
    if [[ $1 == compmc-install ]]; then flags+=(--install); fi
    pilot=${SWORDBOT_MULTISCALE_PILOT_MODELS:-out/multiscale-contested-fresh}
    if [[ -f "$pilot/plan.json" && -f "$pilot/diagnostic.jsonl" ]]; then
      flags+=(--extra-model A-ms-pilot-control "$pilot/A-control.pt" "A / multiscale pilot, control +12M decisions"
              --extra-model A-ms-pilot-edge "$pilot/A-contested.pt" "A / multiscale pilot, contested +12M decisions"
              --extra-model B-ms-pilot-control "$pilot/B-control.pt" "B / multiscale pilot, control +12M decisions"
              --extra-model B-ms-pilot-edge "$pilot/B-contested.pt" "B / multiscale pilot, contested +12M decisions")
    fi
    exec "$python" -B -m diagnostics.compmc_duel ${flags[@]+"${flags[@]}"} --model-root ../SwordBot-terrain-fall \
      --extra-model A-ms611 "$models/A-611.pt" "A / multiscale working-best, +30M decisions" \
      --extra-model A-ms2147 "$models/A-2147.pt" "A / multiscale intermediate, +105.5M decisions" \
      --extra-model A-ms3683 "$models/A-3683.pt" "A / multiscale endpoint, +181.0M decisions" \
      --extra-model B-ms611 "$models/B-611.pt" "B / multiscale endpoint, +30M decisions"
    ;;
  *)
    echo "Usage: $0 {server-only HUMAN_ACCOUNT BOT_ACCOUNT|compmc-build|compmc-install}" >&2
    exit 2
    ;;
esac
