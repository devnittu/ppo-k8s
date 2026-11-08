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
