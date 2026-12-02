from unittest.mock import patch
import httpx
from django.test import SimpleTestCase
from fastapi.testclient import TestClient

from fastapi_service.main import app
from core_app.fastapi_client import check_fastapi_health, predict_adherence_via_fastapi


class FastAPIServiceTests(SimpleTestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_health_endpoint(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["service"], "medisense-fastapi")

    def test_predict_adherence_high_risk(self):
        payload = {
            "dose_adherence_rate": 0.30,
            "missed_streak": 5,
            "refill_latency_days": 7,
            "cancelled_appointments": 2,
            "vital_deviation_score": 0.8,
            "age": 64,
        }
        response = self.client.post("/api/ml/predict-adherence", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["risk_level"], "HIGH")
        self.assertGreaterEqual(data["risk_score"], 60.0)
        self.assertIn("5 consecutive missed doses", data["factors"])
        self.assertIn("Refill 7 day(s) overdue", data["factors"])

    def test_ocr_prescription_stub_endpoint(self):
        response = self.client.post(
            "/api/ocr/prescription",
            files={"file": ("rx.png", b"fake-image-bytes", "image/png")},
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "stub")
        self.assertEqual(data["filename"], "rx.png")
        self.assertEqual(data["medications"], [])

    @patch("core_app.fastapi_client.httpx.get", side_effect=httpx.ConnectError("offline"))
    def test_fastapi_health_client_graceful_fallback(self, _mock_get):
        self.assertIsNone(check_fastapi_health())

    @patch("core_app.fastapi_client.httpx.post", side_effect=httpx.ConnectError("offline"))
    def test_fastapi_predict_client_graceful_fallback(self, _mock_post):
        self.assertIsNone(predict_adherence_via_fastapi({"dose_adherence_rate": 0.9}))

