#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="${PYTHON:-$ROOT/../autoscaler-venv/bin/python}"
if [[ ! -x "$PYTHON" ]]; then PYTHON=python3; fi
cd "$ROOT"
export PYTHONPATH="$ROOT"
export ENABLE_KUBERNETES=false
"$PYTHON" -m uvicorn application.scaling_api:app --host 127.0.0.1 --port 8001 &
APP_PID=$!
"$PYTHON" -m uvicorn autoscaler.controller:app --host 127.0.0.1 --port 8003 &
CONTROLLER_PID=$!
"$PYTHON" -m uvicorn autoscaler.dashboard_api:app --host 127.0.0.1 --port 8002 &
DASHBOARD_PID=$!
trap 'kill "$APP_PID" "$CONTROLLER_PID" "$DASHBOARD_PID"' EXIT
sleep 2
"$PYTHON" -m autoscaler.live_workload --target-url http://127.0.0.1:8001 --scenario spike --duration-seconds "${1:-60}"
