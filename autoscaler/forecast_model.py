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
        self._model.fit(features, history[LAGS:])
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

    @classmethod
    def fit_and_predict(cls, values: np.ndarray, horizon: int) -> np.ndarray:
        return cls().fit(values).predict(values, horizon)
