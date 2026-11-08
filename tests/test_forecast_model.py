import unittest

import numpy as np

from autoscaler.forecast_model import ForecastModel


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


if __name__ == "__main__":
    unittest.main()
