#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export KUBECONFIG="${KUBECONFIG:-$HOME/.kube/config}"
cd "$ROOT"

# Ensure namespace exists
kubectl apply -f deploy/k8s/demo.yaml

# Create/update application source configmap
kubectl create configmap application-source -n autoscaling-demo \
  --from-file=application/scaling_api.py --from-file=application/__init__.py \
  --dry-run=client -o yaml | kubectl apply -f -

# Deploy demo application pod with CPU/RAM resource limits
kubectl apply -f deploy/k8s/demo-source.yaml

# Clean up any legacy pods if present
kubectl -n autoscaling-demo delete deployment ppo-controller dashboard prometheus --ignore-not-found 2>/dev/null || true
kubectl -n autoscaling-demo delete svc ppo-controller dashboard prometheus --ignore-not-found 2>/dev/null || true

# Wait for demo-app to be ready
echo "Waiting for demo-app to roll out..."
kubectl -n autoscaling-demo rollout restart deployment/demo-app
kubectl -n autoscaling-demo rollout status deployment/demo-app --timeout=180s

echo "Kubernetes deployment complete. Active pods:"
kubectl -n autoscaling-demo get pods -o wide
