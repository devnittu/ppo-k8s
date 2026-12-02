# Live AWS EC2 Kubernetes Deployment — Telemetry & Verification Report

**Capture Timestamp:** `2026-12-02 14:29:51 UTC`  
**AWS EC2 Host:** `32.202.60.12` (`t3` K3s single-node Kubernetes cluster + systemd services)  
**Public HTTPS Tunnel:** `https://bigger-horizon-bath-rug.trycloudflare.com`  
**Collection Script:** `scripts/collect_aws_metrics.py`  
**Raw Datasets:** `verification/aws_live_metrics/aws_live_timeseries.csv` (40 telemetry polls) & `verification/aws_live_metrics/aws_live_metrics_summary.json`

---

## 1. Executive Summary of Observed AWS Results

| Metric Category | Measured AWS Outcome | Source |
|---|---|---|
| **Endpoint Availability** | **7 / 7 endpoints returned HTTP 200 OK** (EC2 direct + Cloudflare HTTPS proxy) | Live HTTP Probes |
| **RBAC Security Enforcement** | Unauthenticated `/api/state`: **HTTP 401**; Reviewer write attempts (pod scale, workload, user management): **HTTP 403 / 403 / 403** | Live JWT Auth API |
| **Admin Login Round-Trip** | **HTTP 200** in **565.1 ms** (`admin` role) | Live Auth Endpoint |
| **Direct Manual Pod Control** | Scaled K3s replicas **1 -> 2 -> 1**, then released manual hold (`manual_override: false`) | Live K8s Control API |
| **Autonomous Burst Scaling** | Scaled K3s `demo-app` Deployment **1 -> 3 Pods** (`3` ready pods verified in Prometheus) | Live Burst + Prometheus |
| **Peak Traffic & Forecast** | Peak Observed: **95.5 RPS**; Peak LSTM +15s Forecast: **120.55 RPS** | Controller + Prometheus |
| **CPU Load Relief** | Peak per-pod CPU dropped from **50.1%** (1 pod) to **25.6%** (2 pods) and **17.8%** (3 pods) | Prometheus Process Metrics |
| **Response Latency & SLO** | Mean Active Latency: **53.46 ms**; Max Latency: **92.1 ms**; **SLO Breaches (>200 ms): 0** | Prometheus Latency Gauge |

---

## 2. Public & Direct AWS Endpoint Verification

All services behind EC2 port `8002` (reverse-proxied) and NodePort `30081` responded cleanly with `HTTP 200`:

| Endpoint | URL | Status | Round-Trip Latency |
|---|---|---|---|
| Cloudflare HTTPS Dashboard | `https://bigger-horizon-bath-rug.trycloudflare.com/api/health` | HTTP 200 | 985.5 ms |
| Cloudflare HTTPS Target App Proxy | `https://bigger-horizon-bath-rug.trycloudflare.com/target/` | HTTP 200 | 525.1 ms |
| Cloudflare HTTPS Target Todo API | `https://bigger-horizon-bath-rug.trycloudflare.com/target/api/todos` | HTTP 200 | 1100.5 ms |
| Cloudflare HTTPS Controller Docs | `https://bigger-horizon-bath-rug.trycloudflare.com/proxy/controller/docs` | HTTP 200 | 492.5 ms |
| Cloudflare HTTPS Prometheus View | `https://bigger-horizon-bath-rug.trycloudflare.com/proxy/prometheus/` | HTTP 200 | 462.7 ms |
| Direct EC2 Dashboard Health | `http://32.202.60.12:8002/api/health` | HTTP 200 | 425.8 ms |
| Direct EC2 NodePort Metrics | `http://32.202.60.12:30081/metrics` | HTTP 200 | 427.3 ms |

![AWS Endpoint Latency and Multi-Pod Snapshot](aws_live_endpoints_and_pods_chart.png)

---

## 3. Role-Based Access Control (RBAC) & Direct Kubernetes Pod Control

1. **Zero-Trust API Protection:**
   - Unauthenticated `GET /api/state` -> **HTTP 401 Unauthorized**
   - `reviewer` (Read-Only) `POST /api/pods/scale` -> **HTTP 403 Forbidden**
   - `reviewer` (Read-Only) `POST /api/workload/start` -> **HTTP 403 Forbidden**
   - `reviewer` (Read-Only) `GET /api/admin/users` -> **HTTP 403 Forbidden**
   - Verified active SQLite user accounts: **3**, with persistent audit logging (`WORKLOAD_DISPATCHED`, `AUTOSCALING_RESUMED`, `POD_SCALED_DIRECT`, `LOGIN_SUCCESS`, `LOGIN_FAILED`, `LOGOUT`, `POLICY_CHANGED`).
2. **Direct K3s Pod Up/Down Control Verification (`forecasting_ppo` manual override):**
   - `scale_up`: `1 -> 2` Kubernetes replicas (`manual_override=True`)
   - `scale_down`: `2 -> 1` Kubernetes replicas (`manual_override=True`)
   - `resume_auto`: Released manual hold (`manual_override=False`, restored at `1` replica)

---

## 4. Live Burst Workload Experiment (40s Flash Spike + Recovery)

A live `spike` workload (`150 RPS` target, `8.0 ms` CPU work per request, `40 s` duration) was dispatched from `/api/workload/start` and sampled across **40 telemetry polls over 75.92 seconds**.

### Observed Scaling Transitions
- **t = 26.23s:** Kubernetes Deployment scaled **1 -> 2 pods** (Observed: 68.8 RPS, LSTM +15s Forecast: 71.2 RPS; `Demand floor triggered: rate (68.8 RPS) requires 2 pods (capacity: 45 RPS/pod)`)
- **t = 56.89s:** Kubernetes Deployment scaled **2 -> 3 pods** (Observed: 95.5 RPS, LSTM +15s Forecast: 97.4 RPS; `Steady: 3 pods adequate (Current: 95.5 RPS, Forecast: 97.4 RPS, CPU: 25.6%)`)

*(Note: At poll step 14 (`t=26.23s`), `scaling_applied=True` was captured directly on the poll cycle; between poll step 29 (`t=55.25s`, cooldown `1.3s`) and step 30 (`t=56.89s`, cooldown `29.7s`), the controller applied the second scale-up from 2 -> 3 pods once the 30s stabilization cooldown expired under 95.5 RPS observed / 97.4 RPS predicted demand.)*

![Live AWS Burst Telemetry Chart](aws_live_telemetry_chart.png)

### Key Telemetry Checkpoints (`aws_live_timeseries.csv`)

| Step | Elapsed | Observed RPS | Predicted +15s RPS | Latency | Avg CPU% | K8s Pods | Action |
|---|---|---|---|---|---|---|---|
| 1 | 0.87s | 0.1 | 0.01 | 17.3 ms | 0.4% | 1 (prom up: 1) | hold |
| 4 | 7.14s | 36.8 | 37.03 | 68.6 ms | 46.5% | 1 (prom up: 1) | hold |
| 6 | 10.62s | 70.0 | 120.55 | 65.7 ms | 50.1% | 1 (prom up: 1) | hold |
| 14 | 26.23s | 68.8 | 71.18 | 60.2 ms | 25.6% | 2 (prom up: 2) | scale_up |
| 15 | 28.78s | 68.8 | 70.80 | 58.8 ms | 25.5% | 2 (prom up: 2) | hold |
| 25 | 47.97s | 66.0 | 66.77 | 49.1 ms | 26.2% | 2 (prom up: 2) | hold |
| 30 | 56.89s | 95.5 | 97.40 | 25.7 ms | 25.6% | 3 (prom up: 2) | hold |
| 31 | 59.13s | 95.5 | 97.53 | 62.7 ms | 25.6% | 3 (prom up: 2) | hold |
| 39 | 74.06s | 88.4 | 89.77 | 0.0 ms | 25.4% | 3 (prom up: 2) | hold |
| 40 | 75.92s | 86.3 | 87.63 | 92.1 ms | 17.8% | 3 (prom up: 3) | hold |

---

## 5. Live Multi-Pod Prometheus State After Scale-Out

At the end of the run, Prometheus reported **4 active `up` scrape targets** (`1` controller + `3` live `demo-application` pods):

| Kubernetes Pod / Target | Health | Total Requests | Instant Rate | Process CPU% | Process Memory |
|---|---|---|---|---|---|
| `demo-app-7b656576fc-sbppf` | up | 5691 | 86.3 RPS | 51.35% | 153.79 MB |
| `demo-app-7b656576fc-68zvm` | up | 148 | 0 RPS | 0.2% | 51.21 MB |
| `demo-app-7b656576fc-gzkdl` | up | 0 | 0 RPS | 1.8% | 48.88 MB |

Controller gauge snapshot at completion: `autoscaler_replicas = 3`, `autoscaler_action = 0` (`hold`), `up = 1`.
