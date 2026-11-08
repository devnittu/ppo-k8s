#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export KUBECONFIG="${KUBECONFIG:-$HOME/.kube/config}"
NAMESPACE="${NAMESPACE:-autoscaling-demo}"
WORKLOAD="${WORKLOAD:-}"
WORKLOAD_DURATION="${WORKLOAD_DURATION:-600}"
WORKLOAD_RATE="${WORKLOAD_RATE:-}"
PIDS=()
LOG_DIR="${ROOT}/.demo-logs"

usage() {
  cat <<'EOF'
Start the complete live K3s demonstration.

Usage:
  bash scripts/start_demo.sh
  WORKLOAD=spike bash scripts/start_demo.sh
  WORKLOAD=steady WORKLOAD_RATE=20 bash scripts/start_demo.sh

The script deploys the application, controller, dashboard, and Prometheus,
keeps local port-forwards alive, and optionally starts a workload generator.
Press Ctrl+C to stop the forwards and optional workload.
EOF
}

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  usage
  exit 0
fi

die() {
  echo "ERROR: $*" >&2
  exit 1
}

command -v kubectl >/dev/null 2>&1 || die "kubectl is not available in WSL"
[[ -f "$ROOT/results/ppo_sb3.zip" ]] || die "Missing results/ppo_sb3.zip; train the PPO model first"
kubectl cluster-info >/dev/null 2>&1 || die "K3s is not reachable with KUBECONFIG=$KUBECONFIG"

cleanup() {
  trap - EXIT INT TERM
  for pid in "${PIDS[@]:-}"; do
    kill "$pid" 2>/dev/null || true
  done
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

cd "$ROOT"
mkdir -p "$LOG_DIR"

echo "Deploying the live stack..."
bash "$ROOT/scripts/deploy_k3s.sh" >/tmp/autoscaler-deploy.log
kubectl -n "$NAMESPACE" wait --for=condition=available deployment/demo-app --timeout=180s
kubectl -n "$NAMESPACE" wait --for=condition=available deployment/ppo-controller --timeout=180s
kubectl -n "$NAMESPACE" wait --for=condition=available deployment/dashboard --timeout=180s
kubectl -n "$NAMESPACE" wait --for=condition=available deployment/prometheus --timeout=180s

forward() {
  local service="$1"
  local local_port="$2"
  local remote_port="$3"
  local log_file="$LOG_DIR/${service}.log"
  (
    while true; do
      kubectl -n "$NAMESPACE" port-forward "svc/${service}" "${local_port}:${remote_port}" >>"$log_file" 2>&1 || true
      sleep 2
    done
  ) &
  PIDS+=("$!")
}

echo "Starting local endpoints..."
forward dashboard 18002 8002
forward demo-app 18001 8001
forward ppo-controller 18003 8003
forward prometheus 19090 9090
sleep 3

wait_for_url() {
  local url="$1"
  local label="$2"
  for _ in {1..90}; do
    if curl -fsS --max-time 5 "$url" >/dev/null 2>&1; then
      return 0
    fi
    sleep 2
  done
  die "$label health check failed; inspect $LOG_DIR"
}

wait_for_url http://127.0.0.1:18001/health application
wait_for_url http://127.0.0.1:18003/health controller
wait_for_url http://127.0.0.1:18002/api/state dashboard
wait_for_url http://127.0.0.1:19090/-/ready Prometheus

if [[ -n "$WORKLOAD" ]]; then
  [[ "$WORKLOAD" =~ ^(steady|spike|ramp|periodic)$ ]] || die "WORKLOAD must be steady, spike, ramp, or periodic"
  workload_args=(--target-url http://127.0.0.1:18001 --scenario "$WORKLOAD" --duration-seconds "$WORKLOAD_DURATION")
  if [[ -n "$WORKLOAD_RATE" ]]; then
    workload_args+=(--rate "$WORKLOAD_RATE")
  fi
  echo "Starting $WORKLOAD workload for ${WORKLOAD_DURATION}s..."
  PYTHONPATH="$ROOT" "${PYTHON:-python3}" -m autoscaler.live_workload "${workload_args[@]}" >"$LOG_DIR/workload.log" 2>&1 &
  PIDS+=("$!")
fi

cat <<EOF

Everything is running.

Dashboard:    http://172.21.230.214:30082/
Dashboard API: http://127.0.0.1:18002/api/state
Application:   http://127.0.0.1:18001/health
PPO decision:  http://127.0.0.1:18003/decision
Prometheus:    http://172.21.230.214:30090/

Press Ctrl+C to stop this launcher and its port-forwards.
EOF

while true; do
  sleep 10
  if ! kill -0 "${PIDS[0]}" 2>/dev/null; then
    die "a port-forward stopped; inspect $LOG_DIR"
  fi
done
