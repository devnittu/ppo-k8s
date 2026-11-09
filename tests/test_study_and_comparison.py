import unittest
import numpy as np

from autoscaler.study_horizons import simulate_horizon_run
from autoscaler.compare_autoscalers import simulate_autoscaler


class StudyAndComparisonTests(unittest.TestCase):
    def test_horizon_simulation_generates_valid_metrics(self):
        trace = np.array([20.0, 30.0, 40.0, 50.0, 60.0, 100.0, 150.0, 40.0, 20.0] * 5)
        metrics = simulate_horizon_run(
            workload_trace=trace,
            horizon=3,
            startup_delay=1,
            uncertainty=0.05,
        )
        self.assertIn("mean_latency_ms", metrics)
        self.assertIn("p95_latency_ms", metrics)
        self.assertIn("slo_violation_rate", metrics)
        self.assertIn("replica_hours", metrics)
        self.assertGreater(metrics["mean_latency_ms"], 0.0)

    def test_autoscaler_comparison_simulation(self):
        trace = np.array([20.0, 25.0, 30.0, 45.0, 80.0, 120.0, 60.0, 20.0] * 4)
        for policy in ("hpa", "ppo_reactive", "forecasting_ppo"):
            res = simulate_autoscaler(
                policy_type=policy,
                workload_trace=trace,
                startup_delay=1,
                ppo_agent=None,
            )
            summary = res["summary"]
            self.assertEqual(summary["policy"], policy)
            self.assertIn("slo_violations", summary)
            self.assertIn("scaling_events", summary)
            self.assertEqual(len(res["trajectory"]), len(trace))


if __name__ == "__main__":
    unittest.main()
