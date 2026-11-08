"""Kubernetes replica adapter used by the live controller."""

import os
import subprocess
from dataclasses import dataclass


@dataclass(frozen=True)
class ScaleResult:
    replicas: int
    applied: bool


class KubernetesScaler:
    """Scale one deployment through kubectl, or report a configured dry run."""

    def __init__(
        self,
        deployment: str | None = None,
        namespace: str | None = None,
        enabled: bool | None = None,
        kubectl: str | None = None,
    ) -> None:
        self.deployment = deployment or os.getenv("K8S_DEPLOYMENT", "demo-app")
        self.namespace = namespace or os.getenv("K8S_NAMESPACE", "autoscaling-demo")
        self.enabled = (
            enabled
            if enabled is not None
            else os.getenv("ENABLE_KUBERNETES", "false").lower() == "true"
        )
        self.kubectl = kubectl or os.getenv("KUBECTL", "kubectl")
        self._api = None

    def _api_client(self):
        if self._api is None:
            try:
                from kubernetes import client, config
                if os.getenv("KUBE_IN_CLUSTER", "false").lower() == "true":
                    config.load_incluster_config()
                else:
                    config.load_kube_config()
                self._api = client.AppsV1Api()
            except ImportError as exc:
                raise RuntimeError("kubernetes package is required for API scaling") from exc
        return self._api

    def current_replicas(self, fallback: int) -> int:
        if not self.enabled:
            return fallback
        if os.getenv("KUBE_API", "false").lower() == "true":
            deployment = self._api_client().read_namespaced_deployment(
                self.deployment, self.namespace, _request_timeout=5
            )
            replicas = deployment.spec.replicas
            if replicas is None or replicas < 1:
                raise RuntimeError("Kubernetes deployment returned an invalid replica count")
            return int(replicas)
        command = [
            self.kubectl,
            "get",
            "deployment",
            self.deployment,
            "-n",
            self.namespace,
            "-o",
            "jsonpath={.spec.replicas}",
        ]
        result = subprocess.run(command, check=False, capture_output=True, text=True, timeout=5)
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or "kubectl could not read deployment replicas")
        try:
            replicas = int(result.stdout.strip())
        except ValueError as exc:
            raise RuntimeError("kubectl returned an invalid replica count") from exc
        if replicas < 1:
            raise RuntimeError("Kubernetes deployment replica count must be positive")
        return replicas

    def scale(self, replicas: int) -> ScaleResult:
        if replicas < 1:
            raise ValueError("replicas must be positive")
        if not self.enabled:
            return ScaleResult(replicas=replicas, applied=False)
        if os.getenv("KUBE_API", "false").lower() == "true":
            self._api_client().patch_namespaced_deployment_scale(
                self.deployment,
                self.namespace,
                {"spec": {"replicas": replicas}},
                _request_timeout=5,
            )
            return ScaleResult(replicas=replicas, applied=True)
        command = [
            self.kubectl,
            "scale",
            "deployment",
            self.deployment,
            "-n",
            self.namespace,
            f"--replicas={replicas}",
        ]
        result = subprocess.run(command, check=False, capture_output=True, text=True, timeout=5)
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or "kubectl could not scale deployment")
        return ScaleResult(replicas=replicas, applied=True)
