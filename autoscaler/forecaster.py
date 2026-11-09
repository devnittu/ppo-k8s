"""Workload forecasting evaluation with chronological train/test split and horizon studies."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error

from autoscaler.forecast_model import ForecastModel, EWMAForecastModel, calculate_forecast_metrics
from autoscaler.workload_generator import generate_workload, SCENARIOS

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "autoscaling_timeseries.csv"
WORKLOAD_DATA = ROOT / "data" / "workload.csv"
OUT = ROOT / "results"
LAGS = 6
SEASONAL_LAG = 120
TRAIN_FRACTION = 0.75
INTERVAL_SECONDS = 300
WORKLOAD_INTERVAL_SECONDS = 5


def create_features(values):
    """Each row predicts target interval t from values available through t-1."""
    frame = pd.DataFrame({"actual_rps": values})
    for lag in range(1, LAGS + 1):
        frame[f"lag_{lag}"] = frame["actual_rps"].shift(lag)
    frame[f"seasonal_lag_{SEASONAL_LAG}"] = frame["actual_rps"].shift(SEASONAL_LAG)
    frame["target_interval"] = np.arange(len(frame))
    return frame.dropna().reset_index(drop=True)


def chronological_split(data, split_target):
    """Split forecast targets at a fixed interval, without shuffling."""
    train = data[data.target_interval < split_target].copy()
    test = data[data.target_interval >= split_target].copy()
    if train.empty or test.empty:
        raise ValueError("chronological split must leave non-empty train and test sets")
    if int(train.target_interval.max()) >= int(test.target_interval.min()):
        raise ValueError("training targets must precede all test targets")
    return train, test


def build_forecast_frame(scenario, test, predictions):
    """Return forecast records whose origin is exactly one interval before target."""
    target = test.target_interval.astype(int).to_numpy()
    actual = test.actual_rps.to_numpy(dtype=float)
    predictions = np.asarray(predictions, dtype=float)
    if len(target) != len(actual) or len(target) != len(predictions):
        raise ValueError("test targets, actuals and predictions must have equal lengths")
    return pd.DataFrame({
        "scenario": scenario,
        "interval": target,
        "elapsed_seconds": target * INTERVAL_SECONDS,
        "forecast_origin_interval": target - 1,
        "actual_rps": actual,
        "predicted_rps": predictions,
    })


def evaluate_multi_horizon(values: np.ndarray, split: int, horizons=(1, 3, 6, 12)):
    """Evaluate Ridge vs EWMA baseline across multiple forward-looking horizons."""
    train_vals = values[:split]
    test_vals = values[split:]
    model = ForecastModel().fit(train_vals)
    ewma_model = EWMAForecastModel().fit(train_vals)

    horizon_records = []
    for h in horizons:
        ridge_preds = []
        ewma_preds = []
        actuals = []
        for i in range(len(test_vals) - h):
            known = np.concatenate([train_vals, test_vals[:i]])
            r_pred = model.predict(known[-LAGS:], h)[-1]
            e_pred = ewma_model.predict(known, h)[-1]
            act = test_vals[i + h - 1]
            ridge_preds.append(r_pred)
            ewma_preds.append(e_pred)
            actuals.append(act)

        act_arr = np.array(actuals)
        r_metrics = calculate_forecast_metrics(act_arr, np.array(ridge_preds))
        e_metrics = calculate_forecast_metrics(act_arr, np.array(ewma_preds))

        horizon_records.append({
            "horizon_intervals": h,
            "horizon_seconds": h * INTERVAL_SECONDS,
            "ridge_mae": r_metrics["mae"],
            "ridge_rmse": r_metrics["rmse"],
            "ridge_mape": r_metrics["mape"],
            "ewma_mae": e_metrics["mae"],
            "ewma_rmse": e_metrics["rmse"],
            "ewma_mape": e_metrics["mape"],
            "samples_evaluated": len(actuals),
        })
    return pd.DataFrame(horizon_records)


def main():
    OUT.mkdir(parents=True, exist_ok=True)

    # 1. First ensure workload.csv exists
    if not WORKLOAD_DATA.exists():
        from autoscaler.workload_generator import main as generate_main
        generate_main()

    workload_df = pd.read_csv(WORKLOAD_DATA)

    # 2. Build scenario-level one-step ahead forecasts for evaluate.py
    scenario_forecast_frames = []
    scenario_metrics = []

    for scenario, group in workload_df.groupby("scenario"):
        group = group.sort_values("interval").reset_index(drop=True)
        values = group.request_rate_rps.to_numpy(dtype=float)
        split = int(len(values) * TRAIN_FRACTION)

        # Train model on first 75%
        model = ForecastModel().fit(values[:split])

        # Generate recursive or one-step rolling forecasts on test set
        test_intervals = group.interval.iloc[split:].to_numpy(dtype=int)
        test_actuals = values[split:]
        predictions = []

        for idx, t_int in enumerate(test_intervals):
            # Using demand through t_int - 1
            hist = values[max(0, split + idx - LAGS) : split + idx]
            pred = float(model.predict(hist, 1)[-1])
            predictions.append(max(0.0, pred))

        pred_arr = np.array(predictions)
        frame = pd.DataFrame({
            "scenario": scenario,
            "interval": test_intervals,
            "elapsed_seconds": group.elapsed_seconds.iloc[split:].to_numpy(),
            "forecast_origin_interval": test_intervals - 1,
            "actual_rps": test_actuals,
            "predicted_rps": pred_arr,
        })
        scenario_forecast_frames.append(frame)

        scenario_metrics.append({
            "scenario": scenario,
            "test_first_interval": int(test_intervals[0]),
            "train_last_interval": int(test_intervals[0]) - 1,
            "mae_rps": float(mean_absolute_error(test_actuals, pred_arr)),
            "rmse_rps": float(np.sqrt(mean_squared_error(test_actuals, pred_arr))),
            "test_points": len(test_actuals),
        })

    all_forecasts = pd.concat(scenario_forecast_frames, ignore_index=True)
    all_forecasts.to_csv(OUT / "forecast_results.csv", index=False)
    metrics_df = pd.DataFrame(scenario_metrics)
    metrics_df.to_csv(OUT / "forecast_metrics.csv", index=False)

    # 3. Time-series CPU Evaluation (if autoscaling_timeseries.csv is available)
    if DATA.exists():
        df_ts = pd.read_csv(DATA)
        if {"interval", "elapsed_seconds", "cpu_mean"}.issubset(df_ts.columns):
            ts_values = df_ts.sort_values("interval").cpu_mean.astype(float).to_numpy()
            ts_split = int(len(ts_values) * TRAIN_FRACTION)
            ts_model = ForecastModel().fit(ts_values[:ts_split])
            ts_preds, ts_lower, ts_upper, _ = ts_model.predict_with_intervals(
                ts_values[ts_split - LAGS : ts_split], len(ts_values) - ts_split
            )
            pd.DataFrame({
                "interval": np.arange(ts_split, len(ts_values)),
                "elapsed_seconds": df_ts.elapsed_seconds.iloc[ts_split:].to_numpy(),
                "actual_cpu_percent": ts_values[ts_split:],
                "predicted_cpu_percent": ts_preds,
                "predicted_lower_ci": ts_lower,
                "predicted_upper_ci": ts_upper,
            }).to_csv(OUT / "forecast_cpu_results.csv", index=False)

            horizon_df = evaluate_multi_horizon(ts_values, ts_split, horizons=(1, 3, 6, 12))
            horizon_df.to_csv(OUT / "forecast_horizon_metrics.csv", index=False)

    # Plot forecast vs actual across scenarios
    scenarios = sorted(all_forecasts.scenario.unique())
    fig, axes = plt.subplots(len(scenarios), 1, figsize=(12, 3 * len(scenarios)), constrained_layout=True)
    if len(scenarios) == 1:
        axes = [axes]
    for ax, sc in zip(axes, scenarios):
        sub = all_forecasts[all_forecasts.scenario == sc]
        ax.plot(sub.interval, sub.actual_rps, label="Actual RPS", color="#2b5c8f", lw=1.5)
        ax.plot(sub.interval, sub.predicted_rps, label="Ridge Forecast RPS", color="#d95f02", lw=1.5, ls="--")
        ax.set_title(f"Scenario: {sc} (Hold-out Evaluation)", fontsize=11, fontweight="bold")
        ax.set_xlabel(f"Interval ({INTERVAL_SECONDS}s)")
        ax.set_ylabel("Request Rate (RPS)")
        ax.grid(alpha=0.25)
        ax.legend()

    fig.savefig(OUT / "forecast_plot.png", dpi=150)
    plt.close(fig)

    print(metrics_df.to_string(index=False))
    print(f"Saved forecast files to {OUT}")


if __name__ == "__main__":
    main()
