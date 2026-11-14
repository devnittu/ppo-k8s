#!/usr/bin/env bash
set -euo pipefail

SERVICES=("autoscaler-prometheus" "autoscaler-controller" "autoscaler-dashboard")

is_active_svc() {
  local svc="$1"
  if systemctl is-active --quiet "$svc" 2>/dev/null; then
    return 0
  fi
  if systemctl --user is-active --quiet "$svc" 2>/dev/null; then
    return 0
  fi
  return 1
}

start_all() {
  echo "=== Starting Control Plane and Monitoring Services (systemd) ==="
  if sudo -n true 2>/dev/null || [ "$(id -u)" -eq 0 ]; then
    systemctl daemon-reload
    systemctl enable --now autoscaler-prometheus autoscaler-controller autoscaler-dashboard
  else
    systemctl --user daemon-reload
    systemctl --user enable --now autoscaler-prometheus autoscaler-controller autoscaler-dashboard
  fi

  sleep 1
  echo ""
  echo "All services active:"
  echo " - Prometheus Engine:       http://127.0.0.1:9090/ (or http://localhost:9090/)"
  echo " - PPO Controller API:      http://127.0.0.1:8003/decision"
  echo " - Operations UI Dashboard: http://127.0.0.1:8002/ (or http://localhost:8002/)"
  echo " - Demo App (K8s NodePort): http://127.0.0.1:30081/"
}

stop_all() {
  echo "=== Stopping Services ==="
  if sudo -n true 2>/dev/null || [ "$(id -u)" -eq 0 ]; then
    systemctl stop autoscaler-dashboard autoscaler-controller autoscaler-prometheus || true
  fi
  systemctl --user stop autoscaler-dashboard autoscaler-controller autoscaler-prometheus 2>/dev/null || true
  pkill -f "uvicorn autoscaler.dashboard_api:app" 2>/dev/null || true
  pkill -f "uvicorn autoscaler.controller:app" 2>/dev/null || true
}

status_all() {
  echo "=== Services Status (systemd PID 1) ==="
  for svc in "${SERVICES[@]}"; do
    if is_active_svc "$svc"; then
      echo "  ${svc}: RUNNING (systemd active)"
    else
      echo "  ${svc}: STOPPED"
    fi
  done
  echo ""
  echo "=== Kubernetes Pods in autoscaling-demo ==="
  KUBECONFIG="${KUBECONFIG:-$HOME/.kube/config}" kubectl get pods -n autoscaling-demo 2>/dev/null || true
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
