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

    @patch("autoscaler.controller.scaler")
    def test_manual_scale_up_down_and_resume_auto(self, mock_scaler):
        mock_scaler.enabled = False
        mock_scaler.current_replicas.return_value = 1
        mock_scaler.scale.return_value = type("SR", (), {"replicas": 2, "applied": False})()

        client = TestClient(app)
        up = client.post("/scale", json={"direction": "up"})
        self.assertEqual(up.status_code, 200)
        self.assertEqual(up.json()["actual_kubernetes_replicas"], 2)
        self.assertTrue(up.json()["manual_override"])

        mock_scaler.current_replicas.return_value = 2
        mock_scaler.scale.return_value = type("SR", (), {"replicas": 1, "applied": False})()
        down = client.post("/scale", json={"direction": "down"})
        self.assertEqual(down.status_code, 200)
        self.assertEqual(down.json()["actual_kubernetes_replicas"], 1)

        auto = client.post("/scale/auto")
        self.assertEqual(auto.status_code, 200)
        self.assertFalse(auto.json()["manual_override"])


if __name__ == "__main__":
    unittest.main()
