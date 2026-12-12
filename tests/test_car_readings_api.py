"""Contract tests for latest saved readings, including incomplete cars."""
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


class CarReadingsApiTests(unittest.TestCase):
    def setUp(self):
        self.repository = Mock()
        self.application = Application(repository=self.repository)
        self.now = datetime(2026, 12, 12, tzinfo=timezone.utc)
        self.application.service.utcnow = lambda: self.now
        self.client = TestClient(self.application.app)
        self.url = "/api/v1/cars/CAR-01/readings?run_id=example-run"

    def reading(self, field, value, unit):
        return dict(sensor_field=field, event_id=f"event-{field}", value=Decimal(str(value)),
                    unit=unit, observed_at=datetime(2026, 12, 12, tzinfo=timezone.utc),
                    received_at=datetime(2026, 12, 12, tzinfo=timezone.utc))

    def test_all_six_saved_values_and_source_identities(self):
        rows = [self.reading(*reading) for reading in (
            ("speed", 100, "km/h"), ("throttle", 70, "%"), ("brake_pressure", 0, "bar"),
            ("engine_temperature", 108.25, "deg C"), ("tyre_temperature", 95, "deg C"),
            ("battery_charge", 30, "%"))]
        self.repository.latest_car_readings.return_value = rows
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["car_id"], "CAR-01")
        self.assertEqual(body["run_id"], "example-run")
        self.assertTrue(body["complete"])
        self.assertTrue(body["data_fresh"])
        self.assertEqual(body["stale_readings"], [])
        self.assertEqual(body["missing_readings"], [])
        self.assertEqual(len(body["readings"]), 6)
        self.assertTrue(body["cooling_required"])
        self.assertFalse(body["tyre_warning"])
        self.assertTrue(body["overtake"]["eligible"])
        self.assertEqual(body["overtake"]["reasons"], [])
        for row in rows:
            saved = body["readings"][row["sensor_field"]]
            self.assertEqual(saved["event_id"], row["event_id"])
            self.assertEqual(saved["value"], float(row["value"]))
            self.assertEqual(saved["unit"], row["unit"])
            self.assertIn("observed_at", saved)
            self.assertIn("received_at", saved)
        self.repository.latest_car_readings.assert_called_once_with("example-run", "CAR-01")

    def test_partial_data_does_not_invent_missing_readings(self):
        self.repository.latest_car_readings.return_value = [self.reading("engine_temperature", 108, "deg C")]
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertFalse(body["complete"])
        self.assertFalse(body["data_fresh"])
        self.assertEqual(set(body["readings"]), {"engine_temperature"})
        self.assertEqual(set(body["missing_readings"]), {"speed", "throttle", "brake_pressure", "tyre_temperature", "battery_charge"})
        self.assertFalse(body["overtake"]["eligible"])
        self.assertEqual(body["overtake"]["missing_readings"], ["speed", "throttle", "brake_pressure", "battery_charge"])
        self.assertIsNone(body["overtake"]["checks"]["speed"])
        self.assertTrue(body["cooling_required"])
        self.assertIsNone(body["tyre_warning"])

    def test_combined_temperature_status_boundaries_preserve_saved_values(self):
        from car_model import Car

        for engine, tyre, cooling, warning in (
            (105, Decimal("79.99"), False, True),
            (Decimal("105.01"), 80, True, False),
            (Decimal("104.99"), 110, False, False),
            (108, Decimal("110.01"), True, True),
            (108, 115, True, True),
        ):
            with self.subTest(engine=engine, tyre=tyre):
                rows = [self.reading("engine_temperature", engine, "deg C"),
                        self.reading("tyre_temperature", tyre, "deg C")]
                self.repository.latest_car_readings.return_value = rows
                first = self.client.get(self.url)
                self.assertEqual(first.status_code, 200)
                body = first.json()
                self.assertEqual(body["cooling_required"], cooling)
                self.assertEqual(body["tyre_warning"], warning)
                self.assertEqual(body["readings"]["engine_temperature"]["value"], float(engine))
                self.assertEqual(body["readings"]["tyre_temperature"]["value"], float(tyre))
                self.assertEqual(self.client.get(self.url).json(), body)
                self.assertEqual(rows[0]["value"], Decimal(str(engine)))
                self.assertEqual(rows[1]["value"], Decimal(str(tyre)))
                car = Car("CAR-01", engine_temperature_deg_c=engine, tyre_temperature_deg_c=tyre)
                self.assertEqual(car.show_tyre_warning(), warning)
                self.assertEqual(car.increase_cooling(), cooling)

    def test_missing_temperatures_have_unknown_status_not_false(self):
        self.repository.latest_car_readings.return_value = [self.reading("speed", 100, "km/h")]
        body = self.client.get(self.url).json()
        self.assertIsNone(body["cooling_required"])
        self.assertIsNone(body["tyre_warning"])

    def test_freshness_boundary_and_future_dates_do_not_modify_source_times(self):
        for observed_age, received_age, expected in (
            (0, 0, True), (14.999, 14.999, True), (15, 15, False),
            (16, 0, False), (0, 16, False), (-1, 0, False), (0, -1, False),
        ):
            with self.subTest(observed_age=observed_age, received_age=received_age):
                row = self.reading("speed", 100, "km/h")
                row["observed_at"] = self.now - timedelta(seconds=observed_age)
                row["received_at"] = self.now - timedelta(seconds=received_age)
                original = dict(row)
                self.repository.latest_car_readings.return_value = [row]
                body = self.client.get(self.url).json()
                saved = body["readings"]["speed"]
                self.assertEqual(saved["fresh"], expected)
                self.assertAlmostEqual(saved["age_seconds"], observed_age)
                self.assertEqual(body["stale_readings"], [] if expected else ["speed"])
                self.assertEqual(body["last_observed_at"], saved["observed_at"])
                self.assertEqual(body["last_received_at"], saved["received_at"])
                self.assertEqual(row, original)

    def test_one_fresh_sensor_cannot_hide_other_stale_readings_and_fresh_data_recovers(self):
        rows = [self.reading(*item) for item in (
            ("speed", 100, "km/h"), ("throttle", 70, "%"), ("brake_pressure", 0, "bar"),
            ("engine_temperature", 108, "deg C"), ("tyre_temperature", 95, "deg C"), ("battery_charge", 30, "%"))]
        self.repository.latest_car_readings.return_value = rows
        self.assertTrue(self.client.get(self.url).json()["data_fresh"])
        self.now += timedelta(seconds=15)
        stale = self.client.get(self.url).json()
        self.assertFalse(stale["data_fresh"])
        self.assertEqual(len(stale["stale_readings"]), 6)
        self.assertTrue(stale["overtake"]["eligible"])  # numeric eligibility is separate
        rows[0] = dict(rows[0], observed_at=self.now, received_at=self.now, event_id="fresh-speed")
        mixed = self.client.get(self.url).json()
        self.assertFalse(mixed["data_fresh"])
        self.assertTrue(mixed["readings"]["speed"]["fresh"])
        self.assertEqual(len(mixed["stale_readings"]), 5)
        for row in rows:
            row.update(observed_at=self.now, received_at=self.now)
        self.assertTrue(self.client.get(self.url).json()["data_fresh"])

    def test_overtake_boundaries_agree_with_simulator_and_reads_have_no_effect(self):
        from car_model import Car

        cases = (("speed", 99, False), ("speed", 100, True), ("speed", 300, True),
                 ("speed", 301, False), ("throttle", 69, False), ("throttle", 70, True),
                 ("brake_pressure", Decimal("4.99"), True), ("brake_pressure", 5, False),
                 ("battery_charge", 19, False), ("battery_charge", 20, True))
        units = dict(speed="km/h", throttle="%", brake_pressure="bar", battery_charge="%")
        for field, value, expected in cases:
            with self.subTest(field=field, value=value):
                values = dict(speed=100, throttle=70, brake_pressure=0, battery_charge=30)
                values[field] = value
                rows = [self.reading(sensor, number, units[sensor]) for sensor, number in values.items()]
                self.repository.latest_car_readings.return_value = rows
                first = self.client.get(self.url).json()
                self.assertEqual(first["overtake"]["eligible"], expected)
                self.assertEqual(first["overtake"]["checks"][field], expected)
                self.assertEqual(self.client.get(self.url).json(), first)
                self.assertEqual([row["value"] for row in rows], [Decimal(str(v)) for v in values.values()])
                car = Car("CAR-01", speed_kmh=values["speed"], throttle_pct=values["throttle"],
                          brake_bar=values["brake_pressure"], battery_pct=values["battery_charge"])
                self.assertEqual(car.overtake_eligible(), expected)
                self.assertFalse(car.overtake_enabled)
                if not expected:
                    self.assertEqual(len(first["overtake"]["reasons"]), 1)

    def test_all_failed_guards_are_explained(self):
        self.repository.latest_car_readings.return_value = [self.reading(*item) for item in (
            ("speed", 99, "km/h"), ("throttle", 69, "%"),
            ("brake_pressure", 5, "bar"), ("battery_charge", 19, "%"))]
        decision = self.client.get(self.url).json()["overtake"]
        self.assertFalse(decision["eligible"])
        self.assertEqual(len(decision["reasons"]), 4)
        self.assertTrue(all(value is False for value in decision["checks"].values()))

    def test_absent_run_returns_not_found(self):
        self.repository.latest_car_readings.return_value = []
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_invalid_inputs_are_rejected_before_query(self):
        for url in ("/api/v1/cars/CAR-03/readings?run_id=example-run", "/api/v1/cars/CAR-01/readings",
                    "/api/v1/cars/CAR-01/readings?run_id=", "/api/v1/cars/CAR-01/readings?run_id=bad%27run"):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 400)
        self.repository.latest_car_readings.assert_not_called()

    def test_database_outage_is_safe(self):
        self.repository.latest_car_readings.side_effect = psycopg.OperationalError("private SQL diagnostics")
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private SQL diagnostics", response.text)


if __name__ == "__main__":
    unittest.main()
