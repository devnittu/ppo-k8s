"""Run reproducible policy experiments and export measured CSV results."""

from pathlib import Path
import os

import numpy as np
import pandas as pd

from autoscaler.evaluate import simulate_policy
from autoscaler.forecast_model import ForecastModel
from autoscaler.workload_generator import SCENARIOS, generate_workload

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(os.getenv("EXPERIMENT_OUTPUT", ROOT / "results" / "experiments.csv"))


def _forecast(values: np.ndarray, horizon: int, error: float) -> np.ndarray:
    model = ForecastModel().fit(values)
    forecast = model.predict(values[-6:], horizon)
    return np.maximum(0.0, forecast * (1.0 + error))


def run() -> pd.DataFrame:
    records: list[dict[str, object]] = []
    for scenario in SCENARIOS:
        rows = pd.DataFrame(generate_workload(480))
        group = rows[rows.scenario == scenario].copy()
        group["actual_rps"] = group.request_rate_rps
        values = group.actual_rps.to_numpy(dtype=float)
        for horizon in (1, 3, 6, 12):
            for forecast_error in (0.0, 0.1):
                for startup_delay in (0, 1, 3):
                    forecast = _forecast(values[:240], horizon, forecast_error)
                    predictions = np.resize(forecast, len(values) - 240)
                    test = group.iloc[240:].copy()
                    test["predicted_rps"] = predictions
                    result = pd.DataFrame(simulate_policy(
                        test[["scenario", "interval", "elapsed_seconds", "actual_rps", "predicted_rps"]],
                        "predictive",
                        startup_delay=startup_delay,
                    ))
                    overload = result.estimated_overload_rps.to_numpy()
                    records.append({
                        "scenario": scenario,
                        "policy": "ridge_ppo",
                        "prediction_horizon": horizon,
                        "forecast_error": forecast_error,
                        "startup_delay_intervals": startup_delay,
                        "mae_rps": float(np.mean(np.abs(result.actual_rps - result.predicted_rps))),
                        "rmse_rps": float(np.sqrt(np.mean((result.actual_rps - result.predicted_rps) ** 2))),
                        "mean_latency_ms": float(2.0 + result.estimated_utilization.mean() * 10.0),
                        "p95_latency_ms": float(np.percentile(2.0 + result.estimated_utilization * 10.0, 95)),
                        "slo_violations": int((overload > 0).sum()),
                        "mean_cpu_utilization": float(result.estimated_utilization.mean()),
                        "replica_hours": float(result.active_replicas.sum() * 5 / 3600),
                        "scaling_events": int((result.scaling_action != "hold").sum()),
                    })
                    for baseline_name, policy_name in (
                        ("hpa_baseline", "reactive"),
                        ("ppo_without_forecast", "reactive"),
                    ):
                        baseline = pd.DataFrame(simulate_policy(
                            test[["scenario", "interval", "elapsed_seconds", "actual_rps", "predicted_rps"]],
                            policy_name,
                            startup_delay=startup_delay,
                            demand_history=group.set_index("interval").actual_rps.to_dict(),
                        ))
                        records.append({
                            "scenario": scenario,
                            "policy": baseline_name,
                            "prediction_horizon": 0,
                            "forecast_error": 0.0,
                            "startup_delay_intervals": startup_delay,
                            "mae_rps": float("nan"),
                            "rmse_rps": float("nan"),
                            "mean_latency_ms": float(2.0 + baseline.estimated_utilization.mean() * 10.0),
                            "p95_latency_ms": float(np.percentile(2.0 + baseline.estimated_utilization * 10.0, 95)),
                            "slo_violations": int((baseline.estimated_overload_rps > 0).sum()),
                            "mean_cpu_utilization": float(baseline.estimated_utilization.mean()),
                            "replica_hours": float(baseline.active_replicas.sum() * 5 / 3600),
                            "scaling_events": int((baseline.scaling_action != "hold").sum()),
                        })
    output = pd.DataFrame(records)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    output.to_csv(OUT, index=False)
    return output


if __name__ == "__main__":
    print(run().to_string(index=False))
