#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ -f "/home/itinn/autoscaler-venv/bin/activate" ]]; then
  source /home/itinn/autoscaler-venv/bin/activate
fi

export PYTHONPATH="$ROOT"
export PYTHONUNBUFFERED=1

echo "================================================================="
echo "1. Generating Canonical Workload Profiles"
echo "================================================================="
python3 -m autoscaler.workload_generator

echo "================================================================="
echo "2. Workload Forecasting Model Evaluation & Multi-Horizon Analysis"
echo "================================================================="
python3 -m autoscaler.forecaster

echo "================================================================="
echo "3. Discrete Autoscaling Policy Simulation"
echo "================================================================="
python3 -m autoscaler.evaluate

echo "================================================================="
echo "4. Training Stable-Baselines3 PPO Agent for Kubernetes"
echo "================================================================="
SB3_TIMESTEPS="${SB3_TIMESTEPS:-15000}" python3 -m autoscaler.train_sb3

echo "================================================================="
echo "5. Studying Impact of Prediction Horizons & Scaling Delays"
echo "================================================================="
python3 -m autoscaler.study_horizons

echo "================================================================="
echo "6. Benchmarking HPA vs Reactive PPO vs Forecasting + PPO"
echo "================================================================="
python3 -m autoscaler.compare_autoscalers

echo "================================================================="
echo "Pipeline Execution Completed Successfully!"
echo "All research datasets and plots saved to: $ROOT/results"
echo "================================================================="
