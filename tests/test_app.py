import unittest

from fastapi.testclient import TestClient

from autoscaler.forecast_api import app


class ShowcaseApiTests(unittest.TestCase):
    def test_dashboard_and_forecast_endpoint(self):
        client = TestClient(app)
        self.assertEqual(client.get("/").status_code, 200)
        response = client.get("/api/forecast", params={"scenario": "alibaba_cpu", "horizon": 12})
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(len(payload["forecast"]), 12)
        self.assertEqual(len(payload["plan"]), 12)
        self.assertIn(payload["plan"][0]["action"], {"hold", "scale_up", "scale_down"})

    def test_unknown_scenario_is_rejected(self):
        response = TestClient(app).get("/api/forecast", params={"scenario": "unknown"})
        self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
