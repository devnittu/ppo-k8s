import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from autoscaler.controller import app


class AutoscalerTests(unittest.TestCase):
    @patch("autoscaler.controller.load_agent")
    @patch("autoscaler.controller.requests.get")
    def test_controller_returns_model_decision(self, get, load_agent):
        get.return_value.raise_for_status.return_value = None
        get.return_value.json.return_value = {
            "cpu_percent": 85.0,
            "memory_mb": 50.0,
        }
        agent = load_agent.return_value
        agent.act.return_value = (2, 0.0, 0.0)
        response = TestClient(app).get("/decision")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["source"], "ppo")
        self.assertIn(response.json()["action"], {"scale_up", "hold", "scale_down"})

    @patch("autoscaler.controller.load_agent")
    @patch("autoscaler.controller.requests.get")
    @patch("autoscaler.controller.current_replicas", 2)
    def test_demand_floor_prevents_scale_down_under_sustained_rate(
        self, get, load_agent
    ):
        get.return_value.raise_for_status.return_value = None
        get.return_value.json.return_value = {
            "cpu_percent": 10.0,
            "memory_mb": 50.0,
            "request_rate_rps": 50.0,
        }
        load_agent.return_value.act.return_value = (0, 0.0, 0.0)

        response = TestClient(app).get("/decision")

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["policy_action"], "scale_down")
        self.assertEqual(payload["action"], "hold")
        self.assertEqual(payload["recommended_replicas"], 2)


if __name__ == "__main__":
    unittest.main()
