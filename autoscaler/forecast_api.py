"""Showcase API for future-horizon forecasting and predictive scaling."""
from pathlib import Path

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse

from autoscaler.forecast_model import ForecastModel
from autoscaler.scaling_policy import (
    CPU_TARGET_PERCENT,
    MAX_REPLICAS,
    MIN_REPLICAS,
    recommend_cpu_replicas,
    update_replicas,
)

ROOT = Path(__file__).resolve().parents[1]
REAL_DATA = ROOT / "data" / "autoscaling_timeseries.csv"
WEB = ROOT / "web" / "index.html"
INTERVAL_SECONDS = 300
DEFAULT_HORIZON = 12
MAX_HORIZON = 60

app = FastAPI(title="Predictive Autoscaling Showcase", version="1.0.0")


def load_scenarios() -> dict[str, np.ndarray]:
    if not REAL_DATA.exists():
        raise FileNotFoundError(f"Missing real dataset: {REAL_DATA}")
    frame = pd.read_csv(REAL_DATA).sort_values("interval")
    required = {"interval", "cpu_mean"}
    if not required.issubset(frame.columns):
        raise ValueError(f"autoscaling_timeseries.csv missing columns: {sorted(required - set(frame.columns))}")
    return {"alibaba_cpu": frame.cpu_mean.to_numpy(dtype=float)}


def forecast_horizon(values: np.ndarray, horizon: int) -> np.ndarray:
    """Fit the independent forecast model and predict future points."""
    return ForecastModel.fit_and_predict(values, horizon)


def scaling_plan(current_cpu: float, forecast: np.ndarray) -> list[dict]:
    """Apply bounded one-replica actions every five-minute interval."""
    replicas = recommend_cpu_replicas(current_cpu)
    plan = []
    for step, predicted_rps in enumerate(forecast, start=1):
        desired = recommend_cpu_replicas(predicted_rps)
        next_replicas = update_replicas(replicas, desired, max_step=1)
        capacity = replicas * CPU_TARGET_PERCENT
        plan.append({
            "step": step,
            "seconds_from_now": step * INTERVAL_SECONDS,
            "predicted_cpu_percent": round(float(predicted_rps), 2),
            "current_replicas": replicas,
            "desired_replicas": desired,
            "recommended_replicas": next_replicas,
            "capacity_cpu_percent": round(capacity, 2),
            "estimated_overload_cpu_percent": round(max(0.0, float(predicted_rps) - capacity), 2),
            "action": "scale_up" if next_replicas > replicas else "scale_down" if next_replicas < replicas else "hold",
        })
        replicas = next_replicas
    return plan


def scenario_payload(name: str, values: np.ndarray, horizon: int) -> dict:
    forecast = forecast_horizon(values, horizon)
    plan = scaling_plan(float(values[-1]), forecast)
    return {
        "scenario": name,
        "history_points": int(len(values)),
        "last_observed_cpu_percent": round(float(values[-1]), 2),
        "horizon_steps": horizon,
        "horizon_seconds": horizon * INTERVAL_SECONDS,
        "forecast": [
            {"step": index + 1, "seconds_from_now": (index + 1) * INTERVAL_SECONDS,
             "predicted_cpu_percent": round(float(value), 2)}
            for index, value in enumerate(forecast)
        ],
        "plan": plan,
        "peak_predicted_cpu_percent": round(float(forecast.max()), 2),
        "peak_recommended_replicas": max(row["recommended_replicas"] for row in plan),
        "overload_intervals": sum(row["estimated_overload_cpu_percent"] > 0 for row in plan),
    }


@app.get("/", response_class=FileResponse)
def dashboard():
    return FileResponse(WEB)


@app.get("/api/scenarios")
def scenarios():
    return {"scenarios": sorted(load_scenarios())}


@app.get("/api/forecast")
def forecast(
    scenario: str = Query("alibaba_cpu"),
    horizon: int = Query(DEFAULT_HORIZON, ge=1, le=MAX_HORIZON),
):
    try:
        values = load_scenarios()[scenario]
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Unknown scenario: {scenario}") from exc
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return scenario_payload(scenario, values, horizon)
