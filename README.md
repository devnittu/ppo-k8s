# Predictive Kubernetes Autoscaling Using PPO

## What this project does

This is a live research demonstration, not only a forecasting notebook. Real
HTTP traffic is sent to a FastAPI application, Prometheus collects metrics,
Ridge Regression forecasts future request rate, and Stable-Baselines3 PPO
proposes a Kubernetes scaling action. The controller applies bounded changes
to a real K3s Deployment, while the dashboard displays measured results.

```text
workload -> application -> Prometheus -> Ridge forecast -> PPO
                                                     |
                                                     v
                                      Kubernetes Deployment replicas
                                                     |
                                                     v
                                               live dashboard
```

The integrated objectives are real application traffic and metrics,
configurable forecasting, PPO training and persistence, actual K3s scaling,
four workload patterns, HPA/PPO research comparisons, CSV exports, a live
dashboard, reproducible tests, and one-command startup. PPO remains the
policy; a demand/CPU safety floor prevents an unsafe scale-down when the
measured service still needs capacity. The API exposes both the raw
`policy_action` and protected applied `action`.

This repository contains the integrated research demo:

```text
workload generator -> demo application -> Prometheus
                                  \-> JSON metrics -> Ridge forecast -> PPO -> Kubernetes Deployment scale
```

The controller keeps a bounded request-rate history, predicts a configurable
future horizon with the existing Ridge model, and supplies current CPU,
memory, request rate, forecast, replica count, and metric deltas to PPO.
PPO chooses `scale_up`, `hold`, or `scale_down`. The Kubernetes adapter uses
the in-cluster Apps API when `KUBE_API=true`; local runs use a safe dry run.

The Ridge forecaster uses regularized lag regression. Its validated defaults
are configurable with `FORECAST_ALPHA` (default `100.0`), `FORECAST_LAGS`
(default `6`), and `FORECAST_WINDOW` (default `0`, meaning all available
history). Tune these values only against a chronological held-out trace; on
the bundled CPU trace, alpha `100.0` reduces held-out MAE from about `0.436`
to `0.229`.

## Reproduce the models and experiments

From WSL Ubuntu:

```bash
python3 -m venv ~/autoscaler-venv
~/autoscaler-venv/bin/pip install -r requirements.txt
PYTHONPATH=. ~/autoscaler-venv/bin/python -m unittest discover -s tests -v
MODEL_OUTPUT_DIR="$HOME/autoscaler-results" PYTHONPATH=. \
  ~/autoscaler-venv/bin/python -m autoscaler.train_models
PYTHONPATH=. ~/autoscaler-venv/bin/python -m autoscaler.train_sb3
PYTHONPATH=. ~/autoscaler-venv/bin/python -m experiments.run_experiments
```

The last command writes `results/experiments.csv`. It measures MAE, RMSE,
latency proxies, SLO violations, utilization, replica-hours, and scaling
events for all four deterministic workload patterns while varying horizon,
forecast error, and startup delay. It is a controlled simulator experiment;
cluster measurements must be collected from Prometheus for a deployment run.

The complete research pipeline is also available as:

```bash
bash scripts/run_pipeline.sh
```

It generates the canonical workload, evaluates Ridge forecasts, runs the
scaling simulation, trains PPO, studies forecast horizons and startup delays,
and compares HPA-style reactive scaling with PPO variants. Outputs are saved
under `results/`. These are controlled simulations; Kubernetes measurements
must be collected from Prometheus during a live deployment.

## Local working demonstration

This does not require Kubernetes and never changes cluster state:

```bash
PYTHONPATH=. scripts/run_local_demo.sh 60
```

Open `http://127.0.0.1:8002`. The page shows request rate, forecast,
prediction horizon, PPO action, replica count, CPU, and latency. The
controller uses `ENABLE_KUBERNETES=false`, so `scaling_applied` is false.

## K3s demonstration

The K3s node must have `kubectl`, `nerdctl`, and a running containerd-backed
K3s server. Docker Desktop is not required.

```bash
# On a WSL distribution where you have sudo access:
curl -sfL https://get.k3s.io | sh -
export KUBECONFIG=/etc/rancher/k3s/k3s.yaml
PYTHONPATH=. ~/autoscaler-venv/bin/python -m autoscaler.train_models
bash scripts/build_k3s_images.sh
kubectl apply -f deploy/k8s/demo.yaml
kubectl apply -f deploy/k8s/prometheus.yaml
kubectl -n autoscaling-demo rollout status deployment/demo-app
kubectl -n autoscaling-demo rollout status deployment/ppo-controller
kubectl -n autoscaling-demo port-forward svc/dashboard 8002:8002
```

On this no-Docker WSL setup, use the source-based deployment instead:

```bash
PYTHONPATH=. ~/autoscaler-venv/bin/python -m autoscaler.train_sb3
KUBECONFIG="$HOME/.kube/config" bash scripts/deploy_k3s.sh
```

For the simplest complete launch, use the foreground launcher. It deploys the
stack, starts all port-forwards, verifies health, and keeps everything alive:

```bash
bash scripts/start_demo.sh
```

Press `Ctrl+C` to stop it. To start traffic at the same time:

```bash
WORKLOAD=spike bash scripts/start_demo.sh
WORKLOAD=steady WORKLOAD_RATE=20 bash scripts/start_demo.sh
```

This launcher is the recommended entry point. It expects an already working
K3s cluster and user kubeconfig; it does not install Docker Desktop, K3s, or
cluster software. It deploys source ConfigMaps, waits for HTTP readiness
probes, starts resilient port-forwards, and checks all four services.

The launcher writes temporary logs to `.demo-logs/`. It does not delete
Kubernetes resources when stopped; run it again to reconnect.

`deploy_k3s.sh` uses public `python:3.12-slim` and Prometheus images,
ConfigMaps for source/model artifacts, and the in-cluster Kubernetes API.
The controller's `PROMETHEUS_URL` is set in the manifest, so live decisions
consume Prometheus query results rather than the application JSON endpoint.

In another terminal:

```bash
PYTHONPATH=. ~/autoscaler-venv/bin/python -m autoscaler.live_workload \
  --target-url http://127.0.0.1:8001 --scenario spike --duration-seconds 180
```

For the workload command against the cluster, port-forward the application
first (`kubectl -n autoscaling-demo port-forward svc/demo-app 8001:8001`).
The controller is configured with `KUBE_API=true`, `KUBE_IN_CLUSTER=true`,
and the RBAC permission required to patch only the demo deployment. Verify
real changes with:

```bash
kubectl -n autoscaling-demo get deployment demo-app -w
curl http://127.0.0.1:8002/api/state
curl http://127.0.0.1:30090/api/v1/query?query=autoscaler_replicas
```

To compare the CPU-based HPA baseline in an isolated run, stop the PPO
controller first, apply `deploy/k8s/hpa-baseline.yaml`, run the same workload,
and collect `kubectl get hpa -w` plus Prometheus metrics. Do not run HPA and
the PPO controller against the same Deployment simultaneously.

## Baselines

`autoscaler.evaluate.simulate_policy` provides the reactive baseline
(equivalent to an HPA-style delayed demand signal) and the Ridge predictive
policy. PPO training and inference are implemented in
`autoscaler.train_models` and `autoscaler.controller`; the live deployment
uses Ridge + PPO. Results from a real HPA comparison must be exported from
the cluster rather than inferred from the simulator.

## Troubleshooting

* `503 Missing PPO model artifact`: run `python -m autoscaler.train_models`
  and set `MODEL_PATH` to the generated `.npz`.
* `Kubernetes scaling failed`: check controller logs, the namespace and
  deployment name, and the Role/RoleBinding in `deploy/k8s/demo.yaml`.
* `ImagePullBackOff`: images are local K3s images; rebuild with
  `scripts/build_k3s_images.sh` and confirm `imagePullPolicy: IfNotPresent`.
* No Prometheus data: check both services and `/metrics/prometheus` on the
  application.
* The controller intentionally returns an error instead of silently scaling
  when application metrics, the model, or Kubernetes API is unavailable.

## AWS EKS path

The application and controller images can be pushed to ECR without source
changes. Replace the local image names, NodePorts, and local port-forward
with an Ingress or internal LoadBalancer. Replace the K3s-specific image
loading step with ECR pulls, keep the namespace-scoped RBAC, and deploy
Prometheus using the kube-prometheus-stack or Amazon Managed Service for
Prometheus. Preserve the controller's min/max bounds and add IAM/RBAC and
network-policy review before production use.

## Dashboard-controlled live demo

The dashboard combines application metrics, the PPO decision, Kubernetes
replica data, per-pod Prometheus CPU/memory, and workload controls:

```text
http://172.21.230.214:30082/
```

In the **Workload controls** panel choose a pattern and click **Start
workload**. The controls support stable, spike, gradual, and periodic traffic,
request rate, duration, and real CPU work per request. Use `25`–`50` ms CPU
work at `40`–`50` RPS for a visible demonstration. Requests are generated
concurrently, so the configured RPS is not silently capped by one slow request.
The controller aggregates request rate across live application pods and keeps
at least the replicas required by demand or CPU, even if the PPO policy proposes
scaling down. The raw PPO proposal is exposed as `policy_action`. Click
**Stop workload** to end it.

The combined state endpoint is:

```text
http://127.0.0.1:18002/api/state
```

It returns target metrics, the PPO decision, per-pod metrics, and workload
status. To independently prove Kubernetes actually changed replicas:

```bash
kubectl -n autoscaling-demo get deployment demo-app -w
kubectl -n autoscaling-demo get pods -l app=demo-app -w
```

The CPU work is bounded busy work inside the real `/work` handler. CPU,
latency, request rate, and pod count are measured from the running pods; they
are not hardcoded dashboard values. Kubernetes readiness probes keep Services
from routing traffic to containers while their startup dependencies are still
installing.

## Beginner operation guide

1. Verify K3s access:

   ```bash
   export KUBECONFIG="$HOME/.kube/config"
   kubectl get nodes
   kubectl top nodes
   ```

2. Start the integrated stack:

   ```bash
   cd /home/itinn/autoscaler-model
   bash scripts/start_demo.sh
   ```

3. Open `http://172.21.230.214:30082/`.

4. Choose Stable, Spike, Gradual increase, or Periodic in **Workload
   controls**. For the first demonstration use 50 RPS, 25 ms CPU work, and
   60 seconds, then click **Start workload**.

5. Verify the actual Kubernetes result independently:

   ```bash
   kubectl -n autoscaling-demo get deployment demo-app -w
   kubectl -n autoscaling-demo get pods -l app=demo-app -w
   curl http://127.0.0.1:18002/api/state
   ```

6. Click **Stop workload**. The controller should return to the minimum
   replica count after demand falls.

Important endpoints:

| Component | URL |
|---|---|
| Dashboard | `http://172.21.230.214:30082/` |
| Combined state | `http://127.0.0.1:18002/api/state` |
| Application health | `http://127.0.0.1:18001/health` |
| PPO decision | `http://127.0.0.1:18003/decision` |
| PPO health | `http://127.0.0.1:18003/health` |
| Prometheus | `http://172.21.230.214:30090/` |

## Tuning

Tune Ridge only against a chronological held-out trace. Compare
`FORECAST_ALPHA`, `FORECAST_LAGS`, `FORECAST_WINDOW`, and
`FORECAST_HORIZON`; never randomly shuffle a time series or use future values
when constructing earlier features.

The PPO observation contains normalized CPU, memory, current request rate,
predicted request rate, replica count, CPU delta, and request-rate delta. The
live artifact is `results/ppo_sb3.zip`. Retrain it with:

```bash
PYTHONPATH=. ~/autoscaler-venv/bin/python -m autoscaler.train_sb3
bash scripts/deploy_k3s.sh
```

Default live replica bounds are one to three. The safety floor uses
`SCALE_UP_REQUEST_RATE_PER_REPLICA=45` and `SCALE_UP_CPU_PERCENT=70`.
`SCALE_DOWN_IDLE_RPS=1` releases one replica per controller cycle when
measured demand is idle, even if a recursive forecast is still decaying.

## Troubleshooting

```bash
kubectl -n autoscaling-demo get pods
kubectl -n autoscaling-demo get endpointslice
tail -f .demo-logs/dashboard.log
tail -f .demo-logs/ppo-controller.log
```

If a workload configured for 50 RPS produces less traffic, use the dashboard
or `autoscaler.live_workload`; both use concurrent requests. Confirm the real
rate with `curl http://127.0.0.1:18001/metrics`. If PPO proposes a scale-down
during sustained demand, inspect both `policy_action` (raw PPO) and `action`
(protected result) in `/api/state`. Never run HPA and the PPO controller
against the same Deployment simultaneously.
