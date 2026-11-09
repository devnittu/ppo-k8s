#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
command -v nerdctl >/dev/null || { echo "Install nerdctl or use a K3s-compatible image builder."; exit 1; }
for component in application controller dashboard; do
  nerdctl --namespace k8s.io build -f "deploy/Dockerfile.${component}" -t "autoscaler-demo/${component}:dev" .
done
