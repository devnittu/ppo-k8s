#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export KUBECONFIG="${KUBECONFIG:-$HOME/.kube/config}"
VENV="/home/itinn/autoscaler-venv"
PYTHON="${VENV}/bin/python"
LOG_DIR="${ROOT}/.logs"
PID_DIR="${ROOT}/.pids"
PROMETHEUS_BIN="/home/itinn/prometheus-bin/prometheus"

mkdir -p "$LOG_DIR" "$PID_DIR"

is_running() {
  local pid_file="$1"
  if [[ -f "$pid_file" ]]; then
    local pid
    pid="$(cat "$pid_file" 2>/dev/null || true)"
    if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
      return 0
    fi
  fi
  return 1
}

start_service() {
  local name="$1"
  local pid_file="$PID_DIR/${name}.pid"
  local log_file="$LOG_DIR/${name}.log"
  shift

  if is_running "$pid_file"; then
    echo "[$name] Already running (PID $(cat "$pid_file"))"
    return 0
  fi

  echo "[$name] Starting..."
  setsid nohup "$@" >"$log_file" 2>&1 </dev/null &
  local new_pid=$!
  disown $new_pid 2>/dev/null || true
  echo $new_pid >"$pid_file"
  sleep 1
  if is_running "$pid_file"; then
    echo "[$name] Running (PID $(cat "$pid_file"))"
  else
    echo "[$name] Failed to start. Check $log_file"
    return 1
  fi
}

stop_service() {
  local name="$1"
  local pid_file="$PID_DIR/${name}.pid"
  if is_running "$pid_file"; then
    local pid
    pid="$(cat "$pid_file")"
    echo "[$name] Stopping PID $pid..."
    kill "$pid" 2>/dev/null || true
    for _ in {1..10}; do
      if ! kill -0 "$pid" 2>/dev/null; then break; fi
      sleep 0.5
    done
    if kill -0 "$pid" 2>/dev/null; then
      kill -9 "$pid" 2>/dev/null || true
    fi
    rm -f "$pid_file"
    echo "[$name] Stopped."
  else
    rm -f "$pid_file"
    echo "[$name] Not running."
  fi
}

start_all() {
  cd "$ROOT"
  echo "=== Starting External Control Plane & Monitoring Services ==="

  # 1. Prometheus (Port 9090)
  start_service "prometheus" "$PROMETHEUS_BIN" \
    --config.file="$ROOT/prometheus.yml" \
    --web.listen-address="0.0.0.0:9090" \
    --storage.tsdb.path="$ROOT/.prometheus-data"

  # 2. PPO Controller (Port 8003)
  PYTHONPATH="$ROOT" \
  TARGET_URL="http://127.0.0.1:30081" \
  PROMETHEUS_URL="http://127.0.0.1:9090" \
  ENABLE_KUBERNETES="true" \
  KUBE_API="true" \
  KUBE_IN_CLUSTER="false" \
  K8S_NAMESPACE="autoscaling-demo" \
  K8S_DEPLOYMENT="demo-app" \
  MAX_REPLICAS="6" \
  MAX_REQUEST_RATE="600" \
  MODEL_PATH="$ROOT/results/ppo_sb3.zip" \
  FORECAST_ALPHA="100.0" \
  FORECAST_LAGS="6" \
  FORECAST_WINDOW="0" \
  start_service "controller" "$PYTHON" -m uvicorn autoscaler.controller:app --host 0.0.0.0 --port 8003

  # 3. Dashboard (Port 8002)
  PYTHONPATH="$ROOT" \
  TARGET_URL="http://127.0.0.1:30081" \
  CONTROLLER_URL="http://127.0.0.1:8003" \
  PROMETHEUS_URL="http://127.0.0.1:9090" \
  start_service "dashboard" "$PYTHON" -m uvicorn autoscaler.dashboard_api:app --host 0.0.0.0 --port 8002

  # 4. Demo Port Proxy (Port 30081 - bridges K8s NodePort to Windows localhost)
  start_service "demo-proxy" "$PYTHON" "$ROOT/scripts/port_proxy.py" 30081 30081 127.0.0.1

  echo ""
  echo "All services active:"
  echo " - Prometheus Engine:     http://127.0.0.1:9090/ (or http://localhost:9090/)"
  echo " - PPO Controller:        http://127.0.0.1:8003/decision"
  echo " - Operations UI:         http://127.0.0.1:8002/ (or http://localhost:8002/)"
  echo " - Demo App (K8s Proxy):  http://127.0.0.1:30081/ (or http://localhost:30081/)"
}

stop_all() {
  echo "=== Stopping Services ==="
  stop_service "demo-proxy"
  stop_service "dashboard"
  stop_service "controller"
  stop_service "prometheus"
  pkill -f "uvicorn autoscaler.dashboard_api:app" 2>/dev/null || true
  pkill -f "uvicorn autoscaler.controller:app" 2>/dev/null || true
  pkill -f "scripts/port_proxy.py" 2>/dev/null || true
}

status_all() {
  echo "=== Services Status ==="
  for svc in prometheus controller dashboard demo-proxy; do
    local pid_file="$PID_DIR/${svc}.pid"
    if is_running "$pid_file"; then
      echo "  $svc: RUNNING (PID $(cat "$pid_file"))"
    else
      echo "  $svc: STOPPED"
    fi
  done
  echo ""
  echo "=== Kubernetes Pods in autoscaling-demo ==="
  kubectl get pods -n autoscaling-demo
}

case "${1:-status}" in
  start)
    start_all
    ;;
  stop)
    stop_all
    ;;
  restart)
    stop_all
    sleep 1
    start_all
    ;;
  status)
    status_all
    ;;
  *)
    echo "Usage: $0 {start|stop|restart|status}"
    exit 1
    ;;
esac
