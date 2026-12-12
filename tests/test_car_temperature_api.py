"""HTTP contract for reading saved car engine temperatures."""
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend-api"))

import psycopg
from fastapi.testclient import TestClient
from app.application import Application


class CarTemperatureApiTests(unittest.TestCase):
    def setUp(self):
        self.repository = Mock()
        self.client = TestClient(Application(repository=self.repository).app)
        self.url = "/api/v1/cars/CAR-01/engine-temperature?run_id=example-run"

    def test_saved_value_and_source_identity_are_returned(self):
        self.repository.latest_car_engine_temperature.return_value = dict(
            event_id="source-event", run_id="example-run", car_id="CAR-01",
            engine_temperature=Decimal("107.25"), unit="deg C",
            observed_at=datetime(2026, 12, 12, tzinfo=timezone.utc),
            received_at=datetime(2026, 12, 12, tzinfo=timezone.utc),
        )
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["engine_temperature"], 107.25)
        self.assertEqual(response.json()["event_id"], "source-event")
        self.assertEqual(response.json()["unit"], "deg C")
        self.assertTrue(response.json()["cooling_required"])
        self.assertTrue(response.json()["observed_at"].startswith("2026-12-12T"))
        self.repository.latest_car_engine_temperature.assert_called_once_with("example-run", "CAR-01")

    def test_cooling_threshold_matches_simulator_without_changing_saved_reading(self):
        from car_model import Car

        for temperature, expected in ((Decimal("104.99"), False), (Decimal("105"), False),
                                      (Decimal("105.01"), True), (Decimal("108"), True)):
            with self.subTest(temperature=temperature):
                saved = dict(event_id="threshold-event", run_id="example-run", car_id="CAR-01",
                             engine_temperature=temperature, unit="deg C")
                self.repository.latest_car_engine_temperature.return_value = saved
                for _ in range(2):
                    response = self.client.get(self.url)
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.json()["cooling_required"], expected)
                    self.assertEqual(response.json()["engine_temperature"], float(temperature))
                self.assertNotIn("cooling_required", saved)
                self.assertEqual(saved["engine_temperature"], temperature)
                car = Car("CAR-01", engine_temperature_deg_c=temperature)
                self.assertEqual(car.increase_cooling(), expected)
                self.assertEqual(car.engine_temperature_deg_c, temperature - 3 if expected else temperature)

    def test_missing_reading_is_explicit_not_zero_or_invented(self):
        self.repository.latest_car_engine_temperature.return_value = None
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["error"]["code"], "reading_not_found")

    def test_invalid_car_and_run_are_rejected_before_database_access(self):
        for url in (
            "/api/v1/cars/CAR-03/engine-temperature?run_id=example-run",
            "/api/v1/cars/CAR-01/engine-temperature",
            "/api/v1/cars/CAR-01/engine-temperature?run_id=",
            "/api/v1/cars/CAR-01/engine-temperature?run_id=bad%27run",
        ):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 400)
        self.repository.latest_car_engine_temperature.assert_not_called()

    def test_database_outage_has_safe_response(self):
        self.repository.latest_car_engine_temperature.side_effect = psycopg.OperationalError("private database diagnostics")
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["error"]["code"], "service_unavailable")
        self.assertNotIn("private database diagnostics", response.text)


if __name__ == "__main__":
    unittest.main()
