"""Standalone future-horizon workload forecasting model."""

import os
import numpy as np
from sklearn.linear_model import Ridge

LAGS = int(os.getenv("FORECAST_LAGS", "6"))
DEFAULT_ALPHA = float(os.getenv("FORECAST_ALPHA", "100.0"))
DEFAULT_WINDOW = int(os.getenv("FORECAST_WINDOW", "0"))


class ForecastModel:
    """Regularized one-step model with recursive multi-step prediction."""

    def __init__(self, alpha=DEFAULT_ALPHA, window=DEFAULT_WINDOW):
        if alpha <= 0:
            raise ValueError("alpha must be positive")
        self._model = Ridge(alpha=alpha)
        self.window = window
        self._fitted = False
        self.residual_std = 0.0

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
        # Compute residual standard deviation for real-world uncertainty estimation
        train_preds = self._model.predict(features)
        residuals = np.asarray(targets) - train_preds
        self.residual_std = float(np.std(residuals)) if len(residuals) > 0 else 0.0
        self._fitted = True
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

    def predict_detailed(self, values: np.ndarray, horizon: int) -> dict[str, object]:
        """Multi-step future horizon projection with trend analysis and confidence bounds."""
        preds = self.predict(values, horizon)
        traj = [round(float(p), 2) for p in preds]
        last_observed = float(values[-1]) if len(values) > 0 else 0.0

        # Uncertainty intervals (95% confidence interval widening with horizon step)
        sigma = max(1.0, self.residual_std)
        lower_bounds = []
        upper_bounds = []
        for step, val in enumerate(traj, start=1):
            margin = 1.96 * sigma * np.sqrt(step)
            lower_bounds.append(round(max(0.0, val - margin), 2))
            upper_bounds.append(round(val + margin, 2))

        # Trend and momentum calculation
        slope = (traj[-1] - last_observed) / max(1, horizon)
        if slope > 3.0:
            trend = "surging"
        elif slope > 0.8:
            trend = "rising"
        elif slope < -3.0:
            trend = "dropping"
        elif slope < -0.8:
            trend = "declining"
        else:
            trend = "steady"

        return {
            "trajectory": traj,
            "lower_bounds": lower_bounds,
            "upper_bounds": upper_bounds,
            "trend": trend,
            "slope": round(float(slope), 2),
            "final_predicted_rps": traj[-1] if traj else last_observed,
            "horizon_steps": horizon,
        }

    @classmethod
    def fit_and_predict(cls, values: np.ndarray, horizon: int) -> np.ndarray:
        return cls().fit(values).predict(values, horizon)
