"""History HTTP contract: time ranges, pagination, source values and failures."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend-api"))

import psycopg
from fastapi.testclient import TestClient
from app.application import Application


class CarHistoryApiTests(unittest.TestCase):
    def setUp(self):
        self.repository = Mock()
        self.repository.car_history.return_value = ([], 0)
        self.application = Application(repository=self.repository)
        self.now = datetime(2026, 12, 12, 12, tzinfo=timezone.utc)
        self.application.service.utcnow = lambda: self.now
        self.client = TestClient(self.application.app)
        self.url = "/api/v1/cars/CAR-01/history"

    def test_default_window_and_empty_history_are_explicit(self):
        response = self.client.get(self.url, params=dict(run_id="test-run"))
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(result["items"], [])
        self.assertEqual(result["total"], 0)
        self.assertEqual(result["limit"], 100)
        self.repository.car_history.assert_called_once_with(
            "test-run", "CAR-01", None, self.now - timedelta(minutes=5), self.now, 100, 0)

    def test_sensor_filter_pagination_and_saved_source_fields(self):
        row = dict(event_id="saved-reading", car_id="CAR-01", run_id="test-run", sensor_field="engine_temperature",
                   value=Decimal("107.25"), unit="deg C", observed_at=self.now, received_at=self.now)
        self.repository.car_history.return_value = ([row], 9)
        response = self.client.get(self.url, params=dict(run_id="test-run", sensor_field="engine_temperature", limit=2, offset=4))
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual((result["total"], result["limit"], result["offset"]), (9, 2, 4))
        self.assertEqual(result["items"][0]["value"], 107.25)
        self.assertEqual(result["items"][0]["event_id"], "saved-reading")
        self.assertEqual(result["items"][0]["unit"], "deg C")
        self.assertEqual(row["value"], Decimal("107.25"))
        self.repository.car_history.assert_called_once_with(
            "test-run", "CAR-01", "engine_temperature", self.now-timedelta(minutes=5), self.now, 2, 4)

    def test_timezone_offsets_are_normalised_to_utc(self):
        response = self.client.get(self.url, params=dict(run_id="test-run", start="2026-12-12T18:00:00+07:00",
                                                        end="2026-12-12T19:00:00+07:00"))
        self.assertEqual(response.status_code, 200)
        self.repository.car_history.assert_called_once_with(
            "test-run", "CAR-01", None, datetime(2026, 12, 12, 11, tzinfo=timezone.utc), self.now, 100, 0)

    def test_invalid_filters_rejected_before_database_access(self):
        for params in ({}, dict(run_id="bad'run"), dict(run_id="test-run", sensor_field="smoke"),
                       dict(run_id="test-run", limit=0), dict(run_id="test-run", limit=1001),
                       dict(run_id="test-run", offset=-1), dict(run_id="test-run", offset=100001),
                       dict(run_id="test-run", start="2026-12-12T12:00:00"),
                       dict(run_id="test-run", start="not-a-time"),
                       dict(run_id="test-run", start="2026-12-12T12:00:00Z", end="2026-12-12T11:00:00Z")):
            with self.subTest(params=params):
                self.assertEqual(self.client.get(self.url, params=params).status_code, 400)
        self.assertEqual(self.client.get("/api/v1/cars/CAR-03/history?run_id=test-run").status_code, 400)
        self.repository.car_history.assert_not_called()

    def test_end_only_window_and_equal_bounds(self):
        response = self.client.get(self.url, params=dict(run_id="test-run", end="2026-12-12T12:00:00Z"))
        self.assertEqual(response.status_code, 200)
        self.repository.car_history.assert_called_once_with(
            "test-run", "CAR-01", None, self.now-timedelta(minutes=5), self.now, 100, 0)
        self.assertEqual(self.client.get(self.url, params=dict(run_id="test-run", start=self.now.isoformat(),
                                                             end=self.now.isoformat())).status_code, 400)

    def test_database_outage_returns_safe_unavailable_response(self):
        self.repository.car_history.side_effect = psycopg.OperationalError("private database details")
        response = self.client.get(self.url, params=dict(run_id="test-run"))
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private database details", response.text)

    def test_datetime_underflow_and_offset_overflow_return_safe_bad_request(self):
        client = TestClient(self.application.app, raise_server_exceptions=False)
        for bounds in (dict(end="0001-01-01T00:00:00Z"),
                       dict(start="0001-01-01T00:00:00+07:00"),
                       dict(end="9999-12-31T23:59:59-07:00")):
            with self.subTest(bounds=bounds):
                response = client.get(self.url, params=dict(run_id="test-run", **bounds))
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["error"]["code"], "invalid_request")
        self.repository.car_history.assert_not_called()


if __name__ == "__main__":
    unittest.main()
