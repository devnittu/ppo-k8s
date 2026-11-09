import unittest
import numpy as np

from autoscaler.forecast_model import (
    ForecastModel,
    EWMAForecastModel,
    calculate_forecast_metrics,
)


class ForecastModelTests(unittest.TestCase):
    def test_direct_forecast_tracks_linear_workload(self):
        values = np.arange(60, dtype=float)
        predictions = ForecastModel(alpha=0.01, window=60).fit_and_predict(values, 3)
        np.testing.assert_allclose(predictions, [60.0, 61.0, 62.0], atol=1.5)

    def test_forecast_is_non_negative_and_finite(self):
        values = np.array([4.0, 3.0, 2.0, 1.0] * 20)
        predictions = ForecastModel().fit_and_predict(values, 12)
        self.assertTrue(np.isfinite(predictions).all())
        self.assertTrue((predictions >= 0).all())

    def test_invalid_history_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "finite"):
            ForecastModel().fit(np.array([1.0, np.nan, 2.0, 3.0, 4.0, 5.0, 6.0]))

    def test_predict_with_intervals_produces_valid_bounds(self):
        values = np.sin(np.linspace(0, 10, 100)) * 50 + 100
        model = ForecastModel().fit(values)
        preds, lower, upper, std_err = model.predict_with_intervals(values[-10:], 6)
        self.assertEqual(len(preds), 6)
        self.assertEqual(len(lower), 6)
        self.assertEqual(len(upper), 6)
        self.assertTrue((lower <= preds).all())
        self.assertTrue((preds <= upper).all())
        self.assertTrue((lower >= 0).all())
        # Uncertainty should increase with horizon
        self.assertTrue(np.all(np.diff(std_err) >= 0))

    def test_ewma_and_metrics_calculation(self):
        values = np.array([10.0, 20.0, 30.0, 40.0, 50.0])
        ewma = EWMAForecastModel(alpha=0.5).fit(values)
        preds = ewma.predict(values, 3)
        self.assertEqual(len(preds), 3)
        metrics = calculate_forecast_metrics(np.array([50.0, 50.0, 50.0]), preds)
        self.assertIn("mae", metrics)
        self.assertIn("rmse", metrics)
        self.assertIn("mape", metrics)


if __name__ == "__main__":
    unittest.main()
