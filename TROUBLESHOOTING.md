# Troubleshooting

Check `kubectl get nodes` and `kubectl -n autoscaling-demo get pods` first.
Use `kubectl -n autoscaling-demo logs deployment/ppo-controller` for model,
metrics, and Kubernetes API failures. The controller returns HTTP 503 for
these failures rather than making a success-shaped fallback decision.

If replicas never change, confirm that request rate exceeds the trained
policy's decision boundary, `KUBE_API=true` is set, and the controller
ServiceAccount can `get` and `patch` `deployments/scale`. Prometheus is
independent of the decision loop; inspect `/metrics/prometheus` directly
before debugging dashboard queries.

The repository does not install Docker Desktop. K3s uses containerd and local
images built with `nerdctl --namespace k8s.io`.

## Dashboard disconnected or connection refused

Check forwards, pod readiness, and endpoints:

```bash
ss -ltnp | grep -E ':1800[123]|:19090'
kubectl -n autoscaling-demo get pods
kubectl -n autoscaling-demo get endpointslice
curl http://127.0.0.1:18002/api/state
```

After a rollout, an old port-forward can briefly point at a terminating pod.
The launcher retries automatically; rerunning `bash scripts/start_demo.sh` is
safe and does not delete Kubernetes resources.

## Configured 50 RPS produces less traffic

Use the dashboard workload control or `autoscaler.live_workload`. Both use
concurrent requests; a sequential client is limited by request latency.
Confirm the actual application rate with:

```bash
curl http://127.0.0.1:18001/metrics
curl http://127.0.0.1:18002/api/state
```

## PPO proposes scale-down during demand

Inspect both fields:

```json
{"policy_action": "scale_down", "action": "hold"}
```

`policy_action` is the unmodified PPO output. `action` is the protected
decision after demand/CPU safety bounds. Confirm replicas with `kubectl`.

## Old pod cards remain visible

Prometheus can retain a series briefly after a pod terminates. The dashboard
and controller filter metrics with active `up` targets. Check Prometheus
`/targets` and wait for the next scrape interval.
