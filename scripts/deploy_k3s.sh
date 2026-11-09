#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export KUBECONFIG="${KUBECONFIG:-$HOME/.kube/config}"
cd "$ROOT"
kubectl apply -f deploy/k8s/demo.yaml
kubectl create configmap application-source -n autoscaling-demo \
  --from-file=application/scaling_api.py --from-file=application/__init__.py \
  --dry-run=client -o yaml | kubectl apply -f -
autoscaler_files=()
for file in autoscaler/*.py; do
  autoscaler_files+=(--from-file="$file")
done
kubectl create configmap autoscaler-source -n autoscaling-demo \
  "${autoscaler_files[@]}" --dry-run=client -o yaml | kubectl apply -f -
kubectl create configmap web-source -n autoscaling-demo \
  --from-file=web/live.html --dry-run=client -o yaml | kubectl apply -f -
results_files=(--from-file=results/ppo_sb3.zip)
[[ -f results/autoscaler_comparison.csv ]] && results_files+=(--from-file=results/autoscaler_comparison.csv)
[[ -f results/study_horizons.csv ]] && results_files+=(--from-file=results/study_horizons.csv)
kubectl create configmap autoscaler-model -n autoscaling-demo \
  "${results_files[@]}" --dry-run=client -o yaml | kubectl apply -f -
kubectl apply -f deploy/k8s/demo-source.yaml
kubectl apply -f deploy/k8s/prometheus.yaml
kubectl -n autoscaling-demo rollout restart deployment/ppo-controller deployment/dashboard deployment/demo-app
kubectl -n autoscaling-demo rollout status deployment/demo-app --timeout=180s
kubectl -n autoscaling-demo rollout status deployment/ppo-controller --timeout=180s
kubectl -n autoscaling-demo rollout status deployment/dashboard --timeout=180s
kubectl -n autoscaling-demo rollout status deployment/prometheus --timeout=180s
kubectl -n autoscaling-demo get pods -o wide
