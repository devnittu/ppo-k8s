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

The local mode sets `ENABLE_KUBERNETES=false` and is a functional integration
test without cluster mutation. The K3s manifests enable the in-cluster API
adapter and grant only namespaced Deployment scale permissions.
