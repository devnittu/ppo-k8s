"""One-step-ahead forecasts with chronological per-scenario evaluation."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error
from autoscaler.forecast_model import ForecastModel

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "autoscaling_timeseries.csv"
OUT = ROOT / "results"
LAGS = 6
SEASONAL_LAG = 120
TRAIN_FRACTION = 0.75
INTERVAL_SECONDS = 300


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


def main():
    if not DATA.exists():
        raise SystemExit("Missing data/autoscaling_timeseries.csv. Run preprocessing first.")
    OUT.mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(DATA)
    required = {"interval", "elapsed_seconds", "cpu_mean"}
    if not required.issubset(df.columns):
        raise SystemExit(f"autoscaling_timeseries.csv missing columns: {sorted(required - set(df.columns))}")
    interval_values = pd.to_numeric(df.interval, errors="coerce").to_numpy()
    if not np.isfinite(interval_values).all() or not np.equal(interval_values, np.floor(interval_values)).all():
        raise SystemExit("autoscaling_timeseries.csv intervals must be finite integers")
    values = df.sort_values("interval").cpu_mean.astype(float).to_numpy()
    split = int(len(values) * TRAIN_FRACTION)
    model = ForecastModel().fit(values[:split])
    predictions = model.predict(values[split - LAGS:split], len(values) - split)
    actual = values[split:]
    metrics = [{"target": "cpu_mean", "mae_cpu_percent": mean_absolute_error(actual, predictions),
                "rmse_cpu_percent": np.sqrt(mean_squared_error(actual, predictions)),
                "test_points": len(actual), "train_last_interval": split - 1,
                "test_first_interval": split}]
    result = pd.DataFrame({
        "interval": np.arange(split, len(values)),
        "elapsed_seconds": df.elapsed_seconds.iloc[split:].to_numpy(),
        "actual_cpu_percent": actual,
        "predicted_cpu_percent": predictions,
    })
    result.to_csv(OUT / "forecast_results.csv", index=False)
    pd.DataFrame(metrics).to_csv(OUT / "forecast_metrics.csv", index=False)
    fig, ax = plt.subplots(figsize=(12, 4), constrained_layout=True)
    ax.plot(result.interval, actual, label="Actual CPU mean")
    ax.plot(result.interval, predictions, label="Forecast CPU mean")
    ax.axvline(split, color="black", linestyle="--", alpha=0.5, label="Train/test split")
    ax.set_title("Chronological held-out CPU utilization forecast")
    ax.set_xlabel("Target interval (5 minutes)")
    ax.set_ylabel("CPU utilization (%)")
    ax.grid(alpha=0.25)
    ax.legend()
    fig.savefig(OUT / "forecast_plot.png", dpi=150)
    plt.close(fig)
    print(pd.DataFrame(metrics).to_string(index=False))
    print(f"Saved forecast files to {OUT}")


if __name__ == "__main__":
    main()
