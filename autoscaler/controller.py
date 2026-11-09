"""Live Forecasting + PPO + Kubernetes controller with multi-mode comparison support.

Integrates Prometheus metric scraping, recursive workload forecasting with confidence bounds,
Stable-Baselines3 PPO decision making, and Kubernetes Deployment autoscaling via K8s API.
Supports modes: 'forecasting_ppo' (default), 'ppo_only', and 'hpa'.
"""

import os
from collections import deque
from math import ceil
from pathlib import Path
from typing import Literal, Optional

import numpy as np
import requests
from fastapi import FastAPI, HTTPException, Query, Response
from pydantic import BaseModel

from autoscaler.forecast_model import ForecastModel, LAGS
from autoscaler.kubernetes_scaler import KubernetesScaler
from autoscaler.observation import build_observation as make_observation
from autoscaler.ppo_agent import PPOAgent
from autoscaler.sb3_agent import SB3PPOAgent

TARGET_URL = os.getenv("TARGET_URL", "http://127.0.0.1:8001")
PROMETHEUS_URL = os.getenv("PROMETHEUS_URL", "")
MODEL_PATH = Path(os.getenv("MODEL_PATH", Path(__file__).resolve().parents[1] / "results" / "ppo_agent.npz"))
if not MODEL_PATH.exists() and (Path(__file__).resolve().parents[1] / "results" / "ppo_sb3.zip").exists():
    MODEL_PATH = Path(__file__).resolve().parents[1] / "results" / "ppo_sb3.zip"

MIN_REPLICAS = int(os.getenv("MIN_REPLICAS", "1"))
MAX_REPLICAS = int(os.getenv("MAX_REPLICAS", "3"))
FORECAST_HORIZON = int(os.getenv("FORECAST_HORIZON", "3"))
MAX_REQUEST_RATE = float(os.getenv("MAX_REQUEST_RATE", "250"))
SCALE_UP_REQUEST_RATE_PER_REPLICA = float(
    os.getenv("SCALE_UP_REQUEST_RATE_PER_REPLICA", "45")
)
SCALE_UP_CPU_PERCENT = float(os.getenv("SCALE_UP_CPU_PERCENT", "70"))
SCALE_DOWN_IDLE_RPS = float(os.getenv("SCALE_DOWN_IDLE_RPS", "1"))
DEFAULT_MODE = os.getenv("AUTOSCALER_MODE", "forecasting_ppo")
SLO_LATENCY_THRESHOLD_MS = float(os.getenv("SLO_LATENCY_MS", "20.0"))

app = FastAPI(title="Integrated Predictive Kubernetes Controller", version="2.5.0")
current_replicas = MIN_REPLICAS
previous_cpu = 0.0
previous_rps = 0.0
demand_history: deque[float] = deque(maxlen=240)
scaler = KubernetesScaler()
last_decision: "Decision | None" = None
total_slo_violations = 0


class Decision(BaseModel):
    cpu_percent: float
    memory_mb: float
    request_rate_rps: float
    predicted_rps: float
    predicted_rps_lower: float = 0.0
    predicted_rps_upper: float = 0.0
    prediction_horizon: int
    current_replicas: int
    recommended_replicas: int
    actual_kubernetes_replicas: int
    action: Literal["scale_up", "hold", "scale_down"]
    policy_action: Literal["scale_up", "hold", "scale_down"]
    scaling_applied: bool
    source: Literal["ppo", "hpa"] = "ppo"
    mode: str = "forecasting_ppo"
    estimated_latency_ms: float = 2.0
    slo_violated: bool = False
    policy_reason: str = ""


def load_agent() -> PPOAgent | SB3PPOAgent:
    if not MODEL_PATH.exists():
        raise FileNotFoundError(f"Missing PPO model artifact: {MODEL_PATH}")
    if MODEL_PATH.suffix == ".zip":
        return SB3PPOAgent.load(MODEL_PATH)
    return PPOAgent.load(MODEL_PATH)


def forecast_request_rate_with_uncertainty(current_rate: float) -> tuple[float, float, float]:
    """Forecast future request rate and uncertainty bounds using Ridge regression."""
    history = list(demand_history)
    if len(history) < LAGS + 1:
        return max(0.0, current_rate), max(0.0, current_rate * 0.9), current_rate * 1.1
    model = ForecastModel().fit(np.asarray(history, dtype=float))
    preds, lower, upper, _ = model.predict_with_intervals(
        np.asarray(history[-LAGS:], dtype=float), FORECAST_HORIZON
    )
    return float(preds[-1]), float(lower[-1]), float(upper[-1])


@app.get("/health")
def health() -> dict[str, object]:
    return {
        "status": "ok",
        "model": str(MODEL_PATH),
        "kubernetes_enabled": scaler.enabled,
        "deployment": scaler.deployment,
        "prometheus_enabled": bool(PROMETHEUS_URL),
        "default_mode": DEFAULT_MODE,
        "current_replicas": current_replicas,
    }


def _prometheus_value(query: str) -> Optional[float]:
    if not PROMETHEUS_URL:
        return None
    try:
        response = requests.get(
            f"{PROMETHEUS_URL.rstrip('/')}/api/v1/query",
            params={"query": query},
            timeout=2,
        )
        response.raise_for_status()
        payload = response.json()
        results = payload.get("data", {}).get("result", [])
        if not results:
            return None
        value = float(results[0]["value"][1])
        return value if np.isfinite(value) else None
    except (requests.RequestException, KeyError, TypeError, ValueError):
        return None


def fetch_metrics() -> dict[str, float]:
    """Fetch metrics from Prometheus with graceful fallback to target app endpoint."""
    if PROMETHEUS_URL:
        active = 'and on(pod) up{job="demo-application"} == 1'
        cpu = _prometheus_value(
            f'max(autoscaler_process_cpu_percent{{job="demo-application"}} {active})'
        )
        mem = _prometheus_value(
            f'max(autoscaler_process_memory_mb{{job="demo-application"}} {active})'
        )
        rps = _prometheus_value(
            f'sum(autoscaler_request_rate_rps{{job="demo-application"}} {active})'
        )
        if cpu is not None and mem is not None:
            return {
                "cpu_percent": cpu,
                "memory_mb": mem,
                "request_rate_rps": rps if rps is not None else 0.0,
            }

    # Fallback directly to target application
    response = requests.get(f"{TARGET_URL.rstrip('/')}/metrics", timeout=2)
    response.raise_for_status()
    return response.json()


def compute_estimated_latency(rps: float, reps: int) -> float:
    capacity = max(1, reps) * SCALE_UP_REQUEST_RATE_PER_REPLICA
    utilization = rps / capacity
    if utilization <= 0.8:
        return 2.0 + 8.0 * utilization
    elif utilization <= 1.0:
        return 2.0 + 8.0 * utilization + 25.0 * ((utilization - 0.8) / 0.2) ** 2
    return 35.0 + 60.0 * (utilization - 1.0)


@app.get("/metrics")
def prometheus_metrics() -> Response:
    decision = last_decision
    replicas = decision.actual_kubernetes_replicas if decision else current_replicas
    action = decision.action if decision else "hold"
    action_value = {"scale_up": 1, "hold": 0, "scale_down": -1}[action]
    pred_rps = decision.predicted_rps if decision else 0.0
    lat = decision.estimated_latency_ms if decision else 2.0

    body = (
        "# HELP autoscaler_replicas Current deployment replicas.\n"
        "# TYPE autoscaler_replicas gauge\n"
        f"autoscaler_replicas {replicas}\n"
        "# HELP autoscaler_predicted_rps Forecast request rate.\n"
        "# TYPE autoscaler_predicted_rps gauge\n"
        f"autoscaler_predicted_rps {pred_rps}\n"
        "# HELP autoscaler_action Scaling action (-1 down, 0 hold, 1 up).\n"
        "# TYPE autoscaler_action gauge\n"
        f"autoscaler_action {action_value}\n"
        "# HELP autoscaler_estimated_latency_ms Estimated request latency.\n"
        "# TYPE autoscaler_estimated_latency_ms gauge\n"
        f"autoscaler_estimated_latency_ms {lat}\n"
        "# HELP autoscaler_slo_violations_total Total SLO violations observed.\n"
        "# TYPE autoscaler_slo_violations_total counter\n"
        f"autoscaler_slo_violations_total {total_slo_violations}\n"
    )
    return Response(content=body, media_type="text/plain; version=0.0.4")


@app.get("/decision", response_model=Decision)
def decision(mode: Optional[str] = Query(default=None)) -> Decision:
    global current_replicas, previous_cpu, previous_rps, last_decision, total_slo_violations

    effective_mode = mode or DEFAULT_MODE
    if effective_mode not in ("forecasting_ppo", "ppo_only", "hpa"):
        effective_mode = "forecasting_ppo"

    try:
        metrics = fetch_metrics()
        required = {"cpu_percent", "memory_mb"}
        if not required.issubset(metrics):
            raise ValueError(f"metrics missing fields: {sorted(required - set(metrics))}")
        metrics.setdefault("request_rate_rps", 0.0)
        current_replicas = scaler.current_replicas(current_replicas)
        current_rate = float(metrics["request_rate_rps"])
        if not np.isfinite(current_rate) or current_rate < 0:
            raise ValueError("request_rate_rps must be finite and non-negative")
        demand_history.append(current_rate)

        # Forecast calculation
        if effective_mode == "forecasting_ppo":
            pred_rps, pred_lower, pred_upper = forecast_request_rate_with_uncertainty(current_rate)
        else:
            pred_rps = current_rate
            pred_lower = current_rate
            pred_upper = current_rate

    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"Application metrics unavailable: {exc}") from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (RuntimeError, ValueError, KeyError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    observed_replicas = current_replicas
    cpu_val = float(metrics["cpu_percent"])

    if effective_mode == "hpa":
        # Standard Kubernetes HPA algorithm
        hpa_target_cpu = 70.0
        hpa_recs = int(ceil(observed_replicas * (cpu_val / hpa_target_cpu)))
        demand_floor = min(
            MAX_REPLICAS,
            max(MIN_REPLICAS, ceil(current_rate / SCALE_UP_REQUEST_RATE_PER_REPLICA)),
        )
        desired = int(np.clip(max(hpa_recs, demand_floor), MIN_REPLICAS, MAX_REPLICAS))
        policy_action = (
            "scale_up"
            if desired > observed_replicas
            else "scale_down"
            if desired < observed_replicas
            else "hold"
        )
        action = policy_action
        source = "hpa"
        reason = f"HPA CPU target 70% (observed: {cpu_val:.1f}%)"
    else:
        # PPO Reinforcement Learning policy
        agent = load_agent()
        observation = make_observation(
            cpu_percent=cpu_val,
            memory_mb=float(metrics["memory_mb"]),
            request_rate_rps=current_rate,
            predicted_rps=pred_rps,
            replicas=observed_replicas,
            previous_cpu=previous_cpu,
            previous_rps=previous_rps,
            max_replicas=MAX_REPLICAS,
            max_request_rate=MAX_REQUEST_RATE,
        )
        action_index, _, _ = agent.act(observation, deterministic=True)
        raw_desired = int(np.clip(observed_replicas + action_index - 1, MIN_REPLICAS, MAX_REPLICAS))
        policy_action = (
            "scale_up"
            if raw_desired > observed_replicas
            else "scale_down"
            if raw_desired < observed_replicas
            else "hold"
        )

        # Safety demand floor preventing overload
        demand_floor = min(
            MAX_REPLICAS,
            max(MIN_REPLICAS, ceil(current_rate / SCALE_UP_REQUEST_RATE_PER_REPLICA)),
        )
        if cpu_val >= SCALE_UP_CPU_PERCENT:
            demand_floor = min(MAX_REPLICAS, max(demand_floor, observed_replicas + 1))

        desired = max(raw_desired, demand_floor)
        if (
            observed_replicas > MIN_REPLICAS
            and current_rate <= SCALE_DOWN_IDLE_RPS
            and pred_upper <= SCALE_DOWN_IDLE_RPS
        ):
            desired = observed_replicas - 1
        action = "scale_up" if desired > observed_replicas else "scale_down" if desired < observed_replicas else "hold"
        source = "ppo"
        reason = (
            f"PPO Policy action={policy_action} "
            f"(observed={current_rate:.1f} RPS, predicted={pred_rps:.1f} RPS)"
        )
        if desired < observed_replicas and current_rate <= SCALE_DOWN_IDLE_RPS:
            reason += "; idle-demand safety release"

    # Apply scaling to real Kubernetes Deployment
    try:
        scale_result = scaler.scale(desired)
        actual_replicas = scale_result.replicas if scale_result.applied else observed_replicas
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail=f"Kubernetes scaling failed: {exc}") from exc

    estimated_lat = compute_estimated_latency(current_rate, actual_replicas)
    slo_violated = estimated_lat > SLO_LATENCY_THRESHOLD_MS
    if slo_violated:
        total_slo_violations += 1

    previous_cpu = cpu_val
    previous_rps = current_rate
    current_replicas = actual_replicas

    result = Decision(
        cpu_percent=cpu_val,
        memory_mb=float(metrics["memory_mb"]),
        request_rate_rps=current_rate,
        predicted_rps=pred_rps,
        predicted_rps_lower=pred_lower,
        predicted_rps_upper=pred_upper,
        prediction_horizon=FORECAST_HORIZON,
        current_replicas=observed_replicas,
        recommended_replicas=desired,
        actual_kubernetes_replicas=actual_replicas,
        action=action,
        policy_action=policy_action,
        scaling_applied=scale_result.applied,
        source=source,
        mode=effective_mode,
        estimated_latency_ms=round(estimated_lat, 2),
        slo_violated=slo_violated,
        policy_reason=reason,
    )
    last_decision = result
    return result
