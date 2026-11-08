#!/usr/bin/env bash
set -euo pipefail
python3 -m autoscaler.workload_generator
python3 -m autoscaler.forecaster
python3 -m autoscaler.evaluate
