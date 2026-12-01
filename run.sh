#!/usr/bin/env bash
# Usage: bash run.sh USA     (or: bash run.sh Sweden)
# Runs a smoke test, then repeated measurement rounds every 30 min (UTC grid) until 2026-12-01 07:00 UTC (= 08:00 Stockholm).
set -uo pipefail
LABEL="${1:-}"; [ -z "$LABEL" ] && { echo "usage: bash run.sh <USA|Sweden>"; exit 2; }
cd "$(dirname "$0")"
command -v python3 >/dev/null || { echo "python3 (>=3.9) is required"; exit 1; }
python3 -c 'import sys; sys.exit(0 if sys.version_info>=(3,9) else 1)' || { echo "python3 >= 3.9 required"; exit 1; }
ulimit -n 8192 2>/dev/null || ulimit -n 4096 2>/dev/null || true
mkdir -p "results/$LABEL"
python3 scripts/verify_frozen.py || exit 1
python3 scripts/smoke.py || { echo "SMOKE TEST FAILED - not starting"; exit 1; }
CAF=""; command -v caffeinate >/dev/null && CAF="caffeinate -i -s"   # keep the Mac awake (while on power)
echo "Starting measurement for label=$LABEL. Keep the laptop plugged in. Log: results/$LABEL/scheduler.log"
$CAF python3 scripts/scheduler.py --label "$LABEL" 2>&1 | tee -a "results/$LABEL/scheduler.log"
