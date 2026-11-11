#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export KUBECONFIG="${KUBECONFIG:-$HOME/.kube/config}"
NAMESPACE="${NAMESPACE:-autoscaling-demo}"
WORKLOAD="${WORKLOAD:-}"
WORKLOAD_DURATION="${WORKLOAD_DURATION:-600}"
WORKLOAD_RATE="${WORKLOAD_RATE:-}"

usage() {
  cat <<'EOF'
Start the complete Predictive Autoscaling system.

Usage:
  bash scripts/start_demo.sh
  WORKLOAD=spike bash scripts/start_demo.sh
  WORKLOAD=steady WORKLOAD_RATE=100 bash scripts/start_demo.sh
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

# 1. Check K3s & Kubeconfig
if [[ ! -r "$KUBECONFIG" && -f "/etc/rancher/k3s/k3s.yaml" ]]; then
  mkdir -p "$HOME/.kube"
  cp /etc/rancher/k3s/k3s.yaml "$HOME/.kube/config" 2>/dev/null || true
fi

command -v kubectl >/dev/null 2>&1 || die "kubectl is not available in WSL"
kubectl cluster-info >/dev/null 2>&1 || die "K3s cluster is not reachable with KUBECONFIG=$KUBECONFIG"

# 2. Deploy demo application in Kubernetes
echo "=== Step 1/3: Deploying Demo App in Kubernetes ==="
bash "$ROOT/scripts/deploy_k3s.sh"

# 3. Start Host Control Plane & Monitoring Services (Prometheus, PPO Controller, Dashboard)
echo "=== Step 2/3: Starting Host Control Plane & Dashboard Services ==="
bash "$ROOT/scripts/manage_services.sh" restart

# 4. Verify Endpoints
echo "=== Step 3/3: Verifying Service Endpoints ==="
wait_for_service() {
  local url="$1"
  local name="$2"
  for _ in {1..15}; do
    if curl -fsS --max-time 2 "$url" >/dev/null 2>&1; then
      echo "  [OK] $name is ready ($url)"
      return 0
    fi
    sleep 1
  done
  echo "  [WARN] $name took longer than expected to respond ($url)"
}

wait_for_service "http://127.0.0.1:30081/health" "Demo App (Kubernetes NodePort 30081)"
wait_for_service "http://127.0.0.1:9090/" "Prometheus Engine (Port 9090)"
wait_for_service "http://127.0.0.1:8003/health" "PPO Controller (Port 8003)"
wait_for_service "http://127.0.0.1:8002/" "Operations Dashboard (Port 8002)"

# Optional workload injection
if [[ -n "$WORKLOAD" ]]; then
  [[ "$WORKLOAD" =~ ^(steady|spike|ramp|periodic)$ ]] || die "WORKLOAD must be steady, spike, ramp, or periodic"
  echo "Triggering $WORKLOAD workload via Dashboard API..."
  curl -s -X POST "http://127.0.0.1:8002/api/workload/start" \
    -H "Content-Type: application/json" \
    -d "{\"scenario\":\"$WORKLOAD\", \"duration\":$WORKLOAD_DURATION, \"rate\":${WORKLOAD_RATE:-100}}" || true
fi

cat <<'EOF'

============================================================
           SYSTEM READY & OPERATIONAL
============================================================
  • Operations Dashboard:   http://localhost:8002/
  • Demo Application (K8s): http://localhost:30081/
  • PPO Decision API:       http://localhost:8003/decision
  • Prometheus Engine:      http://localhost:9090/
============================================================
  Only 'demo-app' is running as a pod in Kubernetes.
  Dashboard, Controller, and Prometheus run as native host daemons.
============================================================
EOF
