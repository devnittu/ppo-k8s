$ErrorActionPreference = 'Stop'

python -m autoscaler.workload_generator
python -m autoscaler.forecaster
python -m autoscaler.evaluate
