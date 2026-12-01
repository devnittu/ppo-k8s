"""Live Ridge-forecast plus PPO controller for a Kubernetes deployment."""

import os
import time as _time
from collections import deque
from math import ceil
from pathlib import Path
from typing import Literal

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
MIN_REPLICAS = int(os.getenv("MIN_REPLICAS", "1"))
MAX_REPLICAS = int(os.getenv("MAX_REPLICAS", "6"))
FORECAST_HORIZON = int(os.getenv("FORECAST_HORIZON", "3"))
MAX_REQUEST_RATE = float(os.getenv("MAX_REQUEST_RATE", "600"))
SCALE_UP_REQUEST_RATE_PER_REPLICA = float(
    os.getenv("SCALE_UP_REQUEST_RATE_PER_REPLICA", "45")
)
SCALE_UP_CPU_PERCENT = float(os.getenv("SCALE_UP_CPU_PERCENT", "70"))

# Scaling cooldown: prevent rapid oscillation by enforcing a minimum gap between
# consecutive scale operations (default 30 seconds).
SCALE_COOLDOWN_SECONDS = float(os.getenv("SCALE_COOLDOWN_SECONDS", "30.0"))
_last_scale_time: float = 0.0

# Decision history ring buffer for the /history endpoint
_scale_decision_history: deque = deque(maxlen=50)

app = FastAPI(title="Ridge + PPO Kubernetes Controller", version="2.5.0")
current_replicas = MIN_REPLICAS
manual_override_replicas: int | None = None
previous_cpu = 0.0
previous_rps = 0.0
demand_history: deque[float] = deque(maxlen=240)
scaler = KubernetesScaler()
last_decision: "Decision | None" = None


class ManualScaleRequest(BaseModel):
    direction: Literal["up", "down", "set"] = "set"
    replicas: int | None = None


class Decision(BaseModel):
    cpu_percent: float
    memory_mb: float
    request_rate_rps: float
    predicted_rps: float
    prediction_horizon: int
    current_replicas: int
    recommended_replicas: int
    actual_kubernetes_replicas: int
    action: Literal["scale_up", "hold", "scale_down"]
    policy_action: Literal["scale_up", "hold", "scale_down"]
    scaling_applied: bool
    source: Literal["ppo"] = "ppo"
    policy_reason: str = ""
    scale_cooldown_remaining: float = 0.0
    decision_history: list = []
    manual_override: bool = False
    min_replicas: int = MIN_REPLICAS
    max_replicas: int = MAX_REPLICAS
    # Horizon Intelligence Fields
    predicted_trajectory: list[float] = []
    predicted_lower_bounds: list[float] = []
    predicted_upper_bounds: list[float] = []
    trend: str = "steady"
    horizon_lead_time_seconds: float = 15.0
    proactive_scale: bool = False
    horizon_reasoning: str = ""


def load_agent() -> PPOAgent | SB3PPOAgent:
    if not MODEL_PATH.exists():
        raise FileNotFoundError(f"Missing PPO model artifact: {MODEL_PATH}")
    if MODEL_PATH.suffix == ".zip":
        return SB3PPOAgent.load(MODEL_PATH)
    return PPOAgent.load(MODEL_PATH)


def forecast_request_rate(current_rate: float, horizon: int = FORECAST_HORIZON) -> tuple[float, dict[str, object]]:
    """Forecast the next interval and extract multi-step future trajectory."""
    history = list(demand_history)
    if len(history) < LAGS + 1:
        traj = [round(max(0.0, current_rate), 2)] * horizon
        details = {
            "trajectory": traj,
            "lower_bounds": [round(max(0.0, current_rate - 2.0), 2)] * horizon,
            "upper_bounds": [round(current_rate + 2.0, 2)] * horizon,
            "trend": "steady",
            "slope": 0.0,
            "final_predicted_rps": max(0.0, current_rate),
            "horizon_steps": horizon,
        }
        return max(0.0, current_rate), details

    model = ForecastModel().fit(np.asarray(history, dtype=float))
    details = model.predict_detailed(np.asarray(history[-LAGS:], dtype=float), horizon)
    final_pred = float(details["final_predicted_rps"])
    return final_pred, details


@app.get("/health")
def health() -> dict[str, object]:
    return {
        "status": "ok",
        "model": str(MODEL_PATH),
        "kubernetes_enabled": scaler.enabled,
        "deployment": scaler.deployment,
        "prometheus_enabled": bool(PROMETHEUS_URL),
    }


def _prometheus_value(query: str) -> float:
    response = requests.get(
        f"{PROMETHEUS_URL.rstrip('/')}/api/v1/query",
        params={"query": query},
        timeout=4,
    )
    response.raise_for_status()
    payload = response.json()
    results = payload.get("data", {}).get("result", [])
    if not results:
        raise ValueError(f"Prometheus returned no samples for {query}")
    value = float(results[0]["value"][1])
    if not np.isfinite(value):
        raise ValueError(f"Prometheus returned a non-finite value for {query}")
    return value


def fetch_metrics() -> dict[str, float]:
    if PROMETHEUS_URL:
        try:
            return {
                # Use avg() for CPU so that adding replicas distributes load visibly.
                "cpu_percent": _prometheus_value("avg(autoscaler_process_cpu_percent)"),
                "memory_mb": _prometheus_value("max(autoscaler_process_memory_mb)"),
                "request_rate_rps": _prometheus_value("sum(autoscaler_request_rate_rps)"),
            }
        except Exception:
            pass  # Fallback to direct application endpoint if Prometheus is warming up
    response = requests.get(f"{TARGET_URL.rstrip('/')}/metrics", timeout=5)
    response.raise_for_status()
    return response.json()


@app.get("/metrics")
def prometheus_metrics() -> Response:
    decision = last_decision
    replicas = decision.actual_kubernetes_replicas if decision else current_replicas
    action = decision.action if decision else "hold"
    action_value = {"scale_up": 1, "hold": 0, "scale_down": -1}[action]
    body = (
        "# HELP autoscaler_replicas Current deployment replicas.\n"
        "# TYPE autoscaler_replicas gauge\n"
        f"autoscaler_replicas {replicas}\n"
        "# HELP autoscaler_action Current controller action (1=scale_up, 0=hold, -1=scale_down).\n"
        "# TYPE autoscaler_action gauge\n"
        f"autoscaler_action {action_value}\n"
    )
    return Response(content=body, media_type="text/plain; version=0.0.4")


@app.get("/history")
def decision_history() -> list[dict]:
    """Return recent scaling decision history (last 50 decisions)."""
    return list(_scale_decision_history)


@app.post("/scale")
def manual_scale(req: ManualScaleRequest) -> dict[str, object]:
    """Directly scale Kubernetes pods up, down, or to an exact replica count (Admin override)."""
    global current_replicas, manual_override_replicas, _last_scale_time

    try:
        observed = scaler.current_replicas(current_replicas)
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail=f"Failed to read Kubernetes replicas: {exc}") from exc

    if req.direction == "up":
        target = min(MAX_REPLICAS, observed + 1)
    elif req.direction == "down":
        target = max(MIN_REPLICAS, observed - 1)
    else:
        if req.replicas is None:
            raise HTTPException(status_code=400, detail="replicas count is required when direction is 'set'")
        target = int(np.clip(req.replicas, MIN_REPLICAS, MAX_REPLICAS))

    try:
        scale_result = scaler.scale(target)
    except (OSError, RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=503, detail=f"Kubernetes scaling failed: {exc}") from exc

    actual = scale_result.replicas if (scale_result.applied or not scaler.enabled) else target
    manual_override_replicas = actual
    current_replicas = actual
    _last_scale_time = _time.monotonic()

    action = "scale_up" if actual > observed else "scale_down" if actual < observed else "hold"
    _scale_decision_history.append({
        "time": _time.time(),
        "action": action,
        "replicas": actual,
        "rps": previous_rps,
        "predicted_rps": previous_rps,
        "cpu": previous_cpu,
        "reason": f"Admin Manual Control: Scaled pods {observed} -> {actual}",
        "trend": "manual",
        "lead_time": 0.0,
        "proactive": False,
    })

    return {
        "previous_replicas": observed,
        "target_replicas": target,
        "actual_kubernetes_replicas": actual,
        "scaling_applied": scale_result.applied,
        "action": action,
        "manual_override": True,
        "min_replicas": MIN_REPLICAS,
        "max_replicas": MAX_REPLICAS,
    }


@app.post("/scale/auto")
def resume_auto_scaling() -> dict[str, object]:
    """Clear manual replica override and hand control back to PPO/HPA."""
    global manual_override_replicas, current_replicas
    manual_override_replicas = None
    try:
        current_replicas = scaler.current_replicas(current_replicas)
    except (OSError, RuntimeError):
        pass
    return {
        "manual_override": False,
        "actual_kubernetes_replicas": current_replicas,
        "min_replicas": MIN_REPLICAS,
        "max_replicas": MAX_REPLICAS,
    }


@app.get("/decision", response_model=Decision)
def decision(horizon: int = Query(default=FORECAST_HORIZON, ge=1, le=12)) -> Decision:
    global current_replicas, previous_cpu, previous_rps, last_decision, _last_scale_time
    try:
        metrics = fetch_metrics()
        required = {"cpu_percent", "memory_mb"}
        if not required.issubset(metrics):
            raise ValueError(f"metrics missing fields: {sorted(required - set(metrics))}")
        metrics.setdefault("request_rate_rps", 0.0)
        agent = load_agent()
        current_replicas = scaler.current_replicas(current_replicas)
        current_rate = float(metrics["request_rate_rps"])
        if not np.isfinite(current_rate) or current_rate < 0:
            raise ValueError("request_rate_rps must be finite and non-negative")
        demand_history.append(current_rate)
        predicted_rps, forecast_info = forecast_request_rate(current_rate, horizon=horizon)
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"Application metrics unavailable: {exc}") from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (RuntimeError, ValueError, KeyError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    observed_replicas = current_replicas
    cpu_val = float(metrics["cpu_percent"])
    lead_time = horizon * 5.0
    trend = str(forecast_info.get("trend", "steady"))

    observation = make_observation(
        cpu_val,
        float(metrics["memory_mb"]),
        current_rate,
        predicted_rps,
        observed_replicas,
        previous_cpu,
        previous_rps,
        MAX_REPLICAS,
        MAX_REQUEST_RATE,
    )
    action_index, _, _ = agent.act(observation, deterministic=True)
    desired = int(np.clip(current_replicas + action_index - 1, MIN_REPLICAS, MAX_REPLICAS))
    policy_action = (
        "scale_up"
        if desired > current_replicas
        else "scale_down"
        if desired < current_replicas
        else "hold"
    )

    # Determine proactive scaling vs reactive demand
    proactive = (
        predicted_rps >= SCALE_UP_REQUEST_RATE_PER_REPLICA
        and current_rate < SCALE_UP_REQUEST_RATE_PER_REPLICA
    )
    if proactive:
        horizon_reasoning = (
            f"Pre-warm buffer active: Horizon t+{horizon} projects {predicted_rps:.1f} RPS "
            f"(exceeds {SCALE_UP_REQUEST_RATE_PER_REPLICA:.0f} RPS/pod limit). "
            f"Scaling initiated {lead_time:.0f}s ahead so containers are Ready before traffic peak."
        )
    elif trend in ("surging", "rising"):
        horizon_reasoning = (
            f"Traffic momentum detected: {trend.upper()} trend. Projected peak at t+{horizon}: {predicted_rps:.1f} RPS."
        )
    elif trend in ("dropping", "declining"):
        horizon_reasoning = (
            f"Traffic subsiding: Projected drop to {predicted_rps:.1f} RPS over {lead_time:.0f}s. Preparing scale-down."
        )
    else:
        horizon_reasoning = (
            f"Stable traffic envelope: Projected {predicted_rps:.1f} RPS matches current {observed_replicas}-pod capacity."
        )

    # Keep PPO as the decision maker, but enforce demand and CPU safety floors
    demand_floor = min(
        MAX_REPLICAS,
        max(MIN_REPLICAS, ceil(current_rate / SCALE_UP_REQUEST_RATE_PER_REPLICA)),
    )
    cpu_triggered = False
    if cpu_val >= SCALE_UP_CPU_PERCENT:
        demand_floor = min(MAX_REPLICAS, max(demand_floor, current_replicas + 1))
        cpu_triggered = True

    # If future horizon predicts overload, proactively raise demand floor
    if proactive:
        future_floor = min(
            MAX_REPLICAS,
            max(MIN_REPLICAS, ceil(predicted_rps / SCALE_UP_REQUEST_RATE_PER_REPLICA)),
        )
        demand_floor = max(demand_floor, future_floor)

    desired = max(desired, demand_floor)
    action = "scale_up" if desired > current_replicas else "scale_down" if desired < current_replicas else "hold"

    if action == "scale_up":
        if proactive:
            reason = f"Proactive Horizon Pre-Warm: Surge predicted ({predicted_rps:.1f} RPS at t+{horizon}) -> Scaling to {desired} pods {lead_time:.0f}s early"
        elif policy_action == "scale_up":
            reason = f"PPO Policy: traffic surge predicted ({predicted_rps:.1f} RPS) -> Scale to {desired} pods"
        elif cpu_triggered:
            reason = f"Safety CPU threshold breached: avg CPU ({cpu_val:.1f}%) >= {SCALE_UP_CPU_PERCENT:.0f}% -> Scale to {desired} pods"
        else:
            reason = f"Demand floor triggered: rate ({current_rate:.1f} RPS) requires {desired} pods (capacity: {SCALE_UP_REQUEST_RATE_PER_REPLICA:.0f} RPS/pod)"
    elif action == "scale_down":
        reason = f"PPO Policy: Demand reduced (Current: {current_rate:.1f} RPS, Forecast: {predicted_rps:.1f} RPS) -> Scale down to {desired} pods"
    else:
        reason = f"Steady: {observed_replicas} pods adequate (Current: {current_rate:.1f} RPS, Forecast: {predicted_rps:.1f} RPS, CPU: {cpu_val:.1f}%)"

    # Apply manual admin override if pinned, otherwise apply scaling cooldown
    now_time = _time.monotonic()
    cooldown_remaining = max(0.0, SCALE_COOLDOWN_SECONDS - (now_time - _last_scale_time))
    manual_active = manual_override_replicas is not None
    if manual_active:
        desired = int(np.clip(manual_override_replicas, MIN_REPLICAS, MAX_REPLICAS))
        action = "scale_up" if desired > observed_replicas else "scale_down" if desired < observed_replicas else "hold"
        reason = f"Manual Override Active: Fleet pinned at {desired} pod(s) by Admin. Resume Auto-Scaling to re-enable PPO."
        horizon_reasoning = f"Manual pod control active ({desired} pods pinned). Live demand forecast: {predicted_rps:.1f} RPS."
    elif action != "hold" and cooldown_remaining > 0:
        action = "hold"
        desired = observed_replicas
        reason = f"Scaling Cooldown active ({cooldown_remaining:.0f}s left) -> Holding {observed_replicas} pods to prevent oscillation"

    try:
        if desired != observed_replicas:
            scale_result = scaler.scale(desired)
            actual_replicas = scale_result.replicas if scale_result.applied else current_replicas
            if scale_result.applied:
                _last_scale_time = _time.monotonic()
        else:
            actual_replicas = current_replicas
            scale_result = type("ScaleResultHolder", (), {"applied": False})()
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail=f"Kubernetes scaling failed: {exc}") from exc

    # Record decision in history ring buffer
    _scale_decision_history.append({
        "time": _time.time(),
        "action": action,
        "replicas": actual_replicas,
        "rps": current_rate,
        "predicted_rps": predicted_rps,
        "cpu": cpu_val,
        "reason": reason,
        "trend": trend,
        "lead_time": lead_time,
        "proactive": proactive,
    })

    previous_cpu = cpu_val
    previous_rps = current_rate
    current_replicas = actual_replicas
    result = Decision(
        cpu_percent=cpu_val,
        memory_mb=float(metrics["memory_mb"]),
        request_rate_rps=current_rate,
        predicted_rps=predicted_rps,
        prediction_horizon=horizon,
        current_replicas=observed_replicas,
        recommended_replicas=desired,
        actual_kubernetes_replicas=actual_replicas,
        action=action,
        policy_action=policy_action,
        scaling_applied=scale_result.applied,
        policy_reason=reason,
        scale_cooldown_remaining=round(cooldown_remaining, 1),
        decision_history=list(_scale_decision_history)[-15:],
        manual_override=manual_active,
        min_replicas=MIN_REPLICAS,
        max_replicas=MAX_REPLICAS,
        predicted_trajectory=forecast_info.get("trajectory", []),
        predicted_lower_bounds=forecast_info.get("lower_bounds", []),
        predicted_upper_bounds=forecast_info.get("upper_bounds", []),
        trend=trend,
        horizon_lead_time_seconds=lead_time,
        proactive_scale=proactive,
        horizon_reasoning=horizon_reasoning,
    )
    last_decision = result
    return result
