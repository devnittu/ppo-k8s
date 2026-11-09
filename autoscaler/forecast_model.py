"""Workload forecasting model for Kubernetes predictive autoscaling.

Includes regularized Ridge Regression with recursive multi-step forecasting,
empirical uncertainty estimation (confidence intervals), and baseline comparisons.
"""

import os
from typing import Tuple
import numpy as np
from sklearn.linear_model import Ridge

LAGS = int(os.getenv("FORECAST_LAGS", "6"))
DEFAULT_ALPHA = float(os.getenv("FORECAST_ALPHA", "100.0"))
DEFAULT_WINDOW = int(os.getenv("FORECAST_WINDOW", "0"))


class ForecastModel:
    """Regularized one-step model with recursive multi-step prediction and uncertainty estimation."""

    def __init__(self, alpha: float = DEFAULT_ALPHA, window: int = DEFAULT_WINDOW):
        if alpha <= 0:
            raise ValueError("alpha must be positive")
        self.alpha = alpha
        self._model = Ridge(alpha=alpha)
        self.window = window
        self._fitted = False
        self._residual_std = 0.0

    @staticmethod
    def _features(history: list[float]) -> list[float]:
        if len(history) < LAGS:
            raise ValueError(f"at least {LAGS} history points are required")
        return list(reversed(history[-LAGS:]))

    def fit(self, values: np.ndarray) -> "ForecastModel":
        history = np.asarray(values, dtype=float).tolist()
        if len(history) <= LAGS:
            raise ValueError(f"history must contain more than {LAGS} points")
        if not np.isfinite(history).all():
            raise ValueError("history must contain only finite values")
        if self.window:
            if self.window < LAGS + 1:
                raise ValueError(f"window must be at least {LAGS + 1}")
            history = history[-self.window:]
        features = [self._features(history[:index]) for index in range(LAGS, len(history))]
        targets = history[LAGS:]
        self._model.fit(features, targets)
        self._fitted = True

        # Calculate residual standard error for uncertainty estimation
        predictions = self._model.predict(features)
        residuals = np.array(targets) - predictions
        self._residual_std = float(np.std(residuals)) if len(residuals) > 1 else 1.0
        return self

    def predict(self, values: np.ndarray, horizon: int) -> np.ndarray:
        if not self._fitted:
            raise RuntimeError("fit the forecast model before predicting")
        if horizon < 1:
            raise ValueError("horizon must be positive")
        history = np.asarray(values, dtype=float).tolist()
        if not np.isfinite(history).all():
            raise ValueError("values must contain only finite values")
        predictions = []
        for _ in range(horizon):
            prediction = max(0.0, float(self._model.predict([self._features(history)])[0]))
            predictions.append(prediction)
            history.append(prediction)
        return np.asarray(predictions)

    def predict_with_intervals(
        self, values: np.ndarray, horizon: int, confidence: float = 0.95
    ) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """Return predictions along with (lower, upper, std_errors) confidence intervals.

        Uncertainty expands with prediction horizon due to recursive error compounding.
        """
        predictions = self.predict(values, horizon)
        z = 1.96 if confidence >= 0.95 else 1.645

        # Compound uncertainty over horizon step h: sigma_h = sigma_0 * sqrt(1 + 0.15 * (h - 1))
        steps = np.arange(1, horizon + 1)
        horizon_factors = np.sqrt(1.0 + 0.15 * (steps - 1))
        std_errors = self._residual_std * horizon_factors

        lower = np.maximum(0.0, predictions - z * std_errors)
        upper = np.maximum(0.0, predictions + z * std_errors)
        return predictions, lower, upper, std_errors

    @classmethod
    def fit_and_predict(cls, values: np.ndarray, horizon: int) -> np.ndarray:
        return cls().fit(values).predict(values, horizon)


class EWMAForecastModel:
    """Exponentially Weighted Moving Average baseline forecaster."""

    def __init__(self, alpha: float = 0.3):
        if not 0 < alpha <= 1:
            raise ValueError("alpha must be in (0, 1]")
        self.alpha = alpha
        self.last_ewma = 0.0
        self._fitted = False

    def fit(self, values: np.ndarray) -> "EWMAForecastModel":
        vals = np.asarray(values, dtype=float)
        if len(vals) == 0:
            raise ValueError("values cannot be empty")
        s = vals[0]
        for v in vals[1:]:
            s = self.alpha * v + (1.0 - self.alpha) * s
        self.last_ewma = float(s)
        self._fitted = True
        return self

    def predict(self, values: np.ndarray, horizon: int) -> np.ndarray:
        if not self._fitted:
            self.fit(values)
        return np.full(horizon, max(0.0, self.last_ewma))


def calculate_forecast_metrics(actual: np.ndarray, predicted: np.ndarray) -> dict[str, float]:
    """Calculate standard time-series forecast accuracy metrics."""
    actual = np.asarray(actual, dtype=float)
    predicted = np.asarray(predicted, dtype=float)
    mae = float(np.mean(np.abs(actual - predicted)))
    rmse = float(np.sqrt(np.mean((actual - predicted) ** 2)))
    non_zero = actual > 1e-3
    mape = (
        float(np.mean(np.abs((actual[non_zero] - predicted[non_zero]) / actual[non_zero])) * 100.0)
        if non_zero.any()
        else 0.0
    )
    return {"mae": round(mae, 4), "rmse": round(rmse, 4), "mape": round(mape, 2)}
