# Predictive Kubernetes Autoscaler — Complete Operator & Monitoring Guide

This guide covers everything you need to run, monitor, troubleshoot, and evaluate the **Predictive Kubernetes Autoscaler** powered by regularized Ridge forecasting and Reinforcement Learning (PPO).

---

## 1. Architecture Overview

```
                                 [ Workload Generator (Web UI / CLI) ]
                                                  │
                                                  ▼
                                      [ Service: demo-app:8001 ]
                                      (Load balanced across pods)
                                       /          │          \
                                  [Pod 1]      [Pod 2]      [Pod 3]
                                     │            │            │
                                     └────────────┼────────────┘
                                                  ▼
                                       [ Prometheus (:9090) ]
                                                  │
                          ┌───────────────────────┴───────────────────────┐
                          ▼                                               ▼
               [ Ridge Forecaster ]                            [ PPO Controller (:8003) ]
             Multi-step future horizon                         PPO Agent + Safety Safeguards
                          │                                               │
                          └─────────────────► Observation ◄───────────────┘
                                                   │
                                                   ▼
                                       [ Kubernetes API Client ]
                                        (Patches deployment scale)
```

1. **Synthetic Workload:** Generates Poisson-paced HTTP requests hitting `/work`. Each request performs bounded CPU work (`cpu_work_ms`).
2. **Demo Application (`demo-app`):** FastAPI service exposing `/work`, `/health`, `/metrics`, and `/metrics/prometheus`.
3. **Prometheus:** Scrapes all active `demo-app` pods every 5 seconds, collecting process CPU (`avg`), resident memory (`max`), and request rate (`sum`).
4. **Ridge Forecaster:** Regularized lag regression model (`alpha=100.0`, `lags=6`) predicting multi-step future demand (`h=3`).
5. **PPO Controller (`ppo-controller`):** Evaluates current cluster load, predicted load, CPU, memory, and deltas to choose `scale_up`, `hold`, or `scale_down`, subject to safety demand floors and a 30-second anti-oscillation cooldown.
6. **Operations Dashboard (`dashboard`):** Real-time Chart.js dashboard showing live KPIs, 4 time-series graphs, individual pod cards, decision audit trail, and workload generator controls.

---

## 2. Live URLs & Access Endpoints

| Component | In-Cluster Service | Windows / Host URL | Description |
| :--- | :--- | :--- | :--- |
| **Operations Dashboard** | `svc/dashboard:8002` (NodePort `30082`) | `http://172.21.230.214:30082/` | Interactive Chart.js operations UI |
| **Prometheus Web UI** | `svc/prometheus:9090` (NodePort `30090`) | `http://172.21.230.214:30090/` | Prometheus query & target dashboard |
| **Dashboard State API** | `svc/dashboard:8002` | `http://172.21.230.214:30082/api/state` | Combined live state JSON |
| **Decision History** | `svc/dashboard:8002` | `http://172.21.230.214:30082/api/history` | Last 50 scaling decisions with reasons |
| **Application Metrics** | `svc/demo-app:8001` | Cluster-internal `http://demo-app:8001/metrics` | Real-time pod metrics |
| **Controller Decision** | `svc/ppo-controller:8003` | Cluster-internal `http://ppo-controller:8003/decision` | Raw model evaluation endpoint |

> **Note on Windows Host Access:** If `172.21.230.214` changes after a WSL restart, check the current IP with:
> ```bash
> wsl -d Ubuntu-24.04 ip -4 addr show eth0
> ```

---

## 3. How to Operate & Test the Autoscaler

### A. From the Web Dashboard
1. Open **`http://172.21.230.214:30082/`** in your browser.
2. Under **Workload Controls**:
   - **Pattern:** Select `Spike`, `Stable`, `Gradual Ramp`, or `Periodic`.
   - **Rate (RPS):** e.g., `40` (steady) or `80`–`120` (to trigger scale-up).
   - **CPU ms/req:** Default `5` ms (keeps latency 5–12 ms, well under the 20 ms SLO).
   - **Duration (s):** e.g., `60`–`180` s.
3. Click **▶ Start Workload**.
4. Observe:
   - **Observed vs Forecast RPS:** Both curves track together smoothly.
   - **Pod Scaling:** When rate exceeds ~45 RPS per replica, PPO + safety logic scales up replicas.
   - **Load Balancing:** Watch the **Active Replicas** cards show balanced RPS and CPU dropping per pod.
   - **Scaling Reason:** The **Controller Decision** panel explains exactly why scaling occurred.

### B. From the Command Line (WSL)
Send traffic directly from WSL terminal:
```bash
# Activate virtual environment
source /home/itinn/autoscaler-venv/bin/activate
cd /home/itinn/autoscaler-model

# Run 120 RPS spike traffic for 60 seconds
PYTHONPATH=. python -m autoscaler.live_workload \
  --target-url http://10.43.220.162:8001 \
  --scenario spike \
  --rate 80 \
  --duration-seconds 60
```

---

## 4. Essential `kubectl` Monitoring & Debugging Commands

Always export kubeconfig first if running in a fresh WSL shell:
```bash
export KUBECONFIG="$HOME/.kube/config"
NAMESPACE="autoscaling-demo"
```

### 1. Watch Pods & Scaling in Real Time
```bash
# Watch pods scale up / down live
kubectl -n autoscaling-demo get pods -l app=demo-app -w

# Inspect deployment replicas and status
kubectl -n autoscaling-demo get deployment demo-app
```

### 2. View Real-Time Scaling Events
```bash
# View recent Kubernetes events (scaling events, container starts)
kubectl -n autoscaling-demo get events --sort-by='.lastTimestamp'

# Filter specifically for ReplicaSet scaling events
kubectl -n autoscaling-demo get events --field-selector reason=ScalingReplicaSet
```

### 3. Check Controller & Application Logs
```bash
# Stream PPO controller logs (shows incoming metrics & model decisions)
kubectl -n autoscaling-demo logs -l app=ppo-controller -f --tail=50

# Stream demo application logs
kubectl -n autoscaling-demo logs -l app=demo-app -f --tail=50 --max-log-requests=10

# Stream dashboard logs
kubectl -n autoscaling-demo logs -l app=dashboard -f --tail=50
```

### 4. Inspect Resource Utilization
```bash
# Check CPU & Memory consumption across all pods (via metrics-server)
kubectl top pods -n autoscaling-demo

# Check node utilization
kubectl top nodes
```

### 5. Check Service Endpoints & DNS
```bash
# Verify demo-app endpoints show all active pod IPs
kubectl -n autoscaling-demo get endpoints demo-app

# Check services and NodePorts
kubectl -n autoscaling-demo get svc -o wide
```

---

## 5. Querying Prometheus Directly

Access the Prometheus UI at **`http://172.21.230.214:30090/`** or query via CLI:

| PromQL Query | What it Measures |
| :--- | :--- |
| `sum(autoscaler_request_rate_rps)` | Total cluster-wide request rate (RPS) |
| `avg(autoscaler_process_cpu_percent)` | Average CPU across all application pods |
| `max(autoscaler_process_cpu_percent)` | Hottest single pod CPU utilization |
| `autoscaler_request_rate_rps` | Per-pod load distribution |
| `autoscaler_latency_ms` | Per-pod request latency |
| `autoscaler_replicas` | Replica count recorded by controller |
| `autoscaler_action` | Controller action (`1` = scale up, `0` = hold, `-1` = scale down) |

Example CLI query:
```bash
curl -s "http://172.21.230.214:30090/api/v1/query?query=sum(autoscaler_request_rate_rps)" | jq .
```

---

## 6. Comparing with Kubernetes Native HPA

To run a direct comparison against the reactive CPU-based Horizontal Pod Autoscaler (HPA):

1. **Stop the PPO Controller** (so policies don't conflict):
   ```bash
   kubectl -n autoscaling-demo scale deployment ppo-controller --replicas=0
   ```
2. **Apply the HPA Baseline:**
   ```bash
   kubectl apply -f deploy/k8s/hpa-baseline.yaml
   kubectl -n autoscaling-demo get hpa -w
   ```
3. **Run the Same Workload Pattern:**
   ```bash
   PYTHONPATH=. python -m autoscaler.live_workload --target-url http://10.43.220.162:8001 --scenario spike --duration-seconds 180
   ```
4. **Compare Results:**
   - **HPA (Reactive):** Waits until CPU spikes *after* traffic hits, resulting in delayed scaling and SLO breaches during the ramp-up.
   - **Ridge + PPO (Predictive):** Forecasts demand ahead of time and scales up preemptively, keeping latency well under the 20 ms SLO.
5. **Restore PPO Controller:**
   ```bash
   kubectl delete -f deploy/k8s/hpa-baseline.yaml
   kubectl -n autoscaling-demo scale deployment ppo-controller --replicas=1
   ```

---

## 7. Troubleshooting Cheat Sheet

| Symptom | Cause | Solution |
| :--- | :--- | :--- |
| **Pods not scaling up during spike** | Scaling cooldown is active (30s) to prevent flapping | Check the **Cooldown Bar** in the dashboard. Controller will scale once cooldown reaches `0s`. |
| **Dashboard shows "Disconnected"** | Pod restarted or WSL IP changed | Refresh the browser. Run `kubectl -n autoscaling-demo get pods` to verify all pods are `Running`. |
| **`HTTPConnectionPool Read timed out`** | GIL starvation from excess CPU work | Ensure `cpu_work_ms` is set to `5`–`8` ms in the controls. Health and metrics endpoints are async and respond in `<1ms`. |
| **Missing PPO model error** | `results/ppo_sb3.zip` missing | Train the model with `python -m autoscaler.train_sb3` and redeploy using `bash scripts/deploy_k3s.sh`. |
| **kubectl: permission denied** | Running without KUBECONFIG | Run `export KUBECONFIG="$HOME/.kube/config"` in your bash shell. |
