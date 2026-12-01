#!/usr/bin/env bash
# Usage:  bash run.sh              (reads your location from location.conf)
#         bash run.sh USA_Boston   (overrides LOCATION from the command line)
# Runs a verification + smoke test, then ROUNDS measurement rounds (see location.conf).
set -uo pipefail
cd "$(dirname "$0")"
command -v python3 >/dev/null || { echo "python3 (>=3.9) is required"; exit 1; }
python3 -c 'import sys; sys.exit(0 if sys.version_info>=(3,9) else 1)' || { echo "python3 >= 3.9 required"; exit 1; }
CFG="$(python3 scripts/config.py "${1:-}")" || exit 1
IFS=$'\t' read -r LABEL ROUNDS START_AT <<< "$CFG"
ulimit -n 8192 2>/dev/null || ulimit -n 4096 2>/dev/null || true
python3 scripts/verify_frozen.py || exit 1
python3 scripts/smoke.py || { echo "SMOKE TEST FAILED - not starting"; exit 1; }
CAF=""; command -v caffeinate >/dev/null && CAF="caffeinate -i -s"   # keep the Mac awake (while on power)
ARGS=(--label "$LABEL" --rounds "$ROUNDS"); [ -n "$START_AT" ] && ARGS+=(--start-at "$START_AT")
echo "Starting: location=$LABEL rounds=$ROUNDS${START_AT:+ start_at=$START_AT}. Keep the laptop plugged in, awake, lid open. Log: results/$LABEL/scheduler.log"
$CAF python3 scripts/scheduler.py "${ARGS[@]}" 2>&1 | tee -a "results/$LABEL/scheduler.log"
