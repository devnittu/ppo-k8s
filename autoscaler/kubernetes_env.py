"""Gymnasium environment modeling Kubernetes pod autoscaling dynamics.

Simulates realistic pod startup delay, queuing latency, SLO violations,
resource costs, and thrashing churn.
"""

from typing import Any, Dict, List, Optional, Tuple
import gymnasium as gym
from gymnasium import spaces
import numpy as np

from autoscaler.observation import build_observation
from autoscaler.workload_generator import generate_rate, SCENARIOS


class KubernetesScalingEnv(gym.Env):
    """Realistic discrete-time Kubernetes autoscaling simulation environment."""

    metadata = {"render_modes": []}

    def __init__(
        self,
        workload_scenario: str = "mixed",
        episode_length: int = 240,
        min_replicas: int = 1,
        max_replicas: int = 5,
        replica_capacity_rps: float = 60.0,
        max_request_rate: float = 250.0,
        startup_delay_steps: int = 1,
        slo_latency_threshold_ms: float = 20.0,
        forecast_horizon_steps: int = 3,
        forecast_noise_std: float = 0.0,
        w_slo: float = 2.5,
        w_cost: float = 0.4,
        w_churn: float = 0.2,
        w_overload: float = 3.0,
        custom_workload_trace: Optional[np.ndarray] = None,
    ):
        super().__init__()
        self.workload_scenario = workload_scenario
        self.episode_length = episode_length
        self.min_replicas = min_replicas
        self.max_replicas = max_replicas
        self.replica_capacity_rps = replica_capacity_rps
        self.max_request_rate = max_request_rate
        self.startup_delay_steps = startup_delay_steps
        self.slo_latency_threshold_ms = slo_latency_threshold_ms
        self.forecast_horizon_steps = forecast_horizon_steps
        self.forecast_noise_std = forecast_noise_std

        # Reward weights
        self.w_slo = w_slo
        self.w_cost = w_cost
        self.w_churn = w_churn
        self.w_overload = w_overload

        self.custom_workload_trace = custom_workload_trace

        # Action: 0 = scale down (-1), 1 = hold (0), 2 = scale up (+1)
        self.action_space = spaces.Discrete(3)
        # 7-dimensional observation matching controller contract
        self.observation_space = spaces.Box(
            low=-np.inf, high=np.inf, shape=(7,), dtype=np.float32
        )

        # Internal state
        self.current_step = 0
        self.provisioned_replicas = 1
        self.active_replicas = 1
        self.pending_pods: List[Tuple[int, int]] = []  # list of (ready_at_step, count)
        self.previous_cpu = 15.0
        self.previous_rps = 10.0
        self.workload_series: np.ndarray = np.array([])

    def _generate_scenario_trace(self) -> np.ndarray:
        if self.custom_workload_trace is not None:
            return np.asarray(self.custom_workload_trace, dtype=float)
        
        scenario = self.workload_scenario
        if scenario == "mixed":
            # Pick randomly from the canonical scenarios
            scenario = np.random.choice(SCENARIOS)

        trace = [
            generate_rate(scenario, step) for step in range(self.episode_length + self.forecast_horizon_steps + 10)
        ]
        return np.asarray(trace, dtype=float)

    def _get_future_forecast(self, current_step: int) -> float:
        """Simulate workload forecast at current step with optional noise."""
        target_step = current_step + self.forecast_horizon_steps
        if target_step < len(self.workload_series):
            true_future = self.workload_series[target_step]
        else:
            true_future = self.workload_series[-1]

        if self.forecast_noise_std > 0.0:
            noise = np.random.normal(0.0, self.forecast_noise_std * max(10.0, true_future))
            return max(0.0, float(true_future + noise))
        return max(0.0, float(true_future))

    def _compute_latency_and_cpu(self, rps: float, active_reps: int) -> Tuple[float, float]:
        capacity = max(1, active_reps) * self.replica_capacity_rps
        utilization = rps / capacity
        cpu_percent = min(100.0, max(5.0, utilization * 70.0 + np.random.normal(0, 1.5)))

        # Latency model (M/M/c approximation with queue backlog)
        if utilization <= 0.8:
            latency = 2.0 + 8.0 * utilization
        elif utilization <= 1.0:
            latency = 2.0 + 8.0 * utilization + 25.0 * ((utilization - 0.8) / 0.2) ** 2
        else:
            # Overloaded
            latency = 35.0 + 60.0 * (utilization - 1.0)

        return float(latency), float(cpu_percent)

    def _get_observation(self, rps: float, pred_rps: float, cpu: float) -> np.ndarray:
        mem_mb = 45.0 + self.provisioned_replicas * 15.0
        return build_observation(
            cpu_percent=cpu,
            memory_mb=mem_mb,
            request_rate_rps=rps,
            predicted_rps=pred_rps,
            replicas=self.provisioned_replicas,
            previous_cpu=self.previous_cpu,
            previous_rps=self.previous_rps,
            max_replicas=self.max_replicas,
            max_request_rate=self.max_request_rate,
        ).astype(np.float32)

    def reset(
        self, *, seed: Optional[int] = None, options: Optional[Dict[str, Any]] = None
    ) -> Tuple[np.ndarray, Dict[str, Any]]:
        super().reset(seed=seed)
        if seed is not None:
            np.random.seed(seed)

        self.workload_series = self._generate_scenario_trace()
        self.current_step = 0
        self.provisioned_replicas = 1
        self.active_replicas = 1
        self.pending_pods = []
        self.previous_cpu = 15.0
        self.previous_rps = float(self.workload_series[0])

        current_rps = float(self.workload_series[0])
        pred_rps = self._get_future_forecast(0)
        _, cpu = self._compute_latency_and_cpu(current_rps, self.active_replicas)

        obs = self._get_observation(current_rps, pred_rps, cpu)
        return obs, {"scenario": self.workload_scenario, "initial_replicas": 1}

    def step(self, action: int) -> Tuple[np.ndarray, float, bool, bool, Dict[str, Any]]:
        action_delta = int(action) - 1  # 0 -> -1, 1 -> 0, 2 -> +1
        old_provisioned = self.provisioned_replicas
        new_provisioned = int(
            np.clip(old_provisioned + action_delta, self.min_replicas, self.max_replicas)
        )
        actual_delta = new_provisioned - old_provisioned

        # Advance pending pods
        self.current_step += 1
        due_pods = sum(count for ready_step, count in self.pending_pods if ready_step <= self.current_step)
        self.active_replicas += due_pods
        self.pending_pods = [
            (ready_step, count) for ready_step, count in self.pending_pods if ready_step > self.current_step
        ]

        if actual_delta > 0:
            if self.startup_delay_steps == 0:
                self.active_replicas += actual_delta
            else:
                self.pending_pods.append(
                    (self.current_step + self.startup_delay_steps, actual_delta)
                )
        elif actual_delta < 0:
            # Scale down: cancel pending pods first, then active pods
            reduction = -actual_delta
            updated_pending = []
            for ready_step, count in self.pending_pods:
                cancelled = min(count, reduction)
                count -= cancelled
                reduction -= cancelled
                if count > 0:
                    updated_pending.append((ready_step, count))
            self.pending_pods = updated_pending
            self.active_replicas = max(self.min_replicas, self.active_replicas - reduction)

        self.provisioned_replicas = new_provisioned

        # Current workload at this step
        current_rps = float(self.workload_series[min(self.current_step, len(self.workload_series) - 1)])
        capacity = self.active_replicas * self.replica_capacity_rps
        overload_rps = max(0.0, current_rps - capacity)

        latency, cpu = self._compute_latency_and_cpu(current_rps, self.active_replicas)
        slo_violated = latency > self.slo_latency_threshold_ms or overload_rps > 0.0

        # Reward components
        cost_penalty = self.w_cost * (self.provisioned_replicas / self.max_replicas)
        churn_penalty = self.w_churn * abs(actual_delta)
        overload_penalty = self.w_overload * (overload_rps / self.replica_capacity_rps)
        slo_penalty = self.w_slo * (1.0 if slo_violated else 0.0)

        reward = -(cost_penalty + churn_penalty + overload_penalty + slo_penalty)

        terminated = self.current_step >= self.episode_length
        pred_rps = self._get_future_forecast(self.current_step) if not terminated else 0.0

        obs = (
            self._get_observation(current_rps, pred_rps, cpu)
            if not terminated
            else np.zeros(7, dtype=np.float32)
        )

        info = {
            "current_step": self.current_step,
            "action": ["scale_down", "hold", "scale_up"][int(action)],
            "action_delta": actual_delta,
            "provisioned_replicas": self.provisioned_replicas,
            "active_replicas": self.active_replicas,
            "request_rate_rps": current_rps,
            "predicted_rps": pred_rps,
            "latency_ms": latency,
            "slo_violated": slo_violated,
            "cpu_percent": cpu,
            "overload_rps": overload_rps,
        }

        self.previous_cpu = cpu
        self.previous_rps = current_rps

        return obs, float(reward), terminated, False, info
