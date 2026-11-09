# Architecture

1. `autoscaler.live_workload` sends steady, spike, ramp, or periodic traffic
   to `application.scaling_api`.
2. The application records request rate, latency, CPU, memory, and exposes
   JSON plus Prometheus text metrics.
3. `autoscaler.controller` retains live request-rate history and calls
   `ForecastModel` for a configurable recursive Ridge forecast.
4. The controller builds the same seven-dimensional observation used by PPO
   training and asks `PPOAgent` for one of three actions.
5. `KubernetesScaler` reads and patches the named Deployment through the
   in-cluster Kubernetes API, enforcing minimum and maximum replicas in the
   controller before the patch.
6. Prometheus scrapes application and controller metrics. The dashboard
   presents the latest application metrics and controller decision.

The controller queries active Prometheus targets only. Request rate is summed
across active application pods; CPU and memory use the hottest active pod.
This prevents stale or partial pod samples from hiding a real workload after a
replica change.

## Safety and failure behavior

The controller enforces `MIN_REPLICAS` and `MAX_REPLICAS`, validates finite
metrics, and returns explicit errors when metrics, the model, or Kubernetes is
unavailable. It does not convert infrastructure failures into successful
looking scaling decisions.

PPO remains the policy source. A demand/CPU floor protects the service if PPO
proposes a scale-down while measured demand still requires capacity. The
decision response contains both the raw `policy_action` and protected applied
`action`. When both measured and forecast demand are idle, an idle-capacity
guard releases one excess replica per cycle so a PPO hold cannot leave the
service permanently overprovisioned.

## Deployment modes

- **Local mode:** three Uvicorn processes and a local workload generator;
  Kubernetes scaling is disabled.
- **Source-based K3s mode:** Python and Prometheus images plus ConfigMaps,
  suitable for constrained WSL without Docker Desktop.
- **Image-based mode:** `nerdctl` builds application, controller, and
  dashboard images for containerd-backed K3s.

Readiness probes are required because source-based pods install dependencies
before starting Uvicorn. Services must not route traffic until HTTP endpoints
respond.

The local mode sets `ENABLE_KUBERNETES=false` and is a functional integration
test without cluster mutation. The K3s manifests enable the in-cluster API
adapter and grant only namespaced Deployment scale permissions.
