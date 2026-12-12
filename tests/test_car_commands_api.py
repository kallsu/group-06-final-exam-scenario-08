"""Authorisation, stale-data rejection and command/state correlation contracts."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import secrets
import sys
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend-api"))

from fastapi.testclient import TestClient
from app.application import Application
from app.data.car_mqtt import CarMqtt
from app.services.car_command_service import CarCommandService
from app.services.telemetry_service import TelemetryService


class Transport:
    run_id = "test-run"
    connected = True

    def __init__(self):
        self.published = []
        self.result = True
        self.on_publish = lambda payload: None

    def start(self, receive):
        self.receive = receive

    def stop(self):
        pass

    def publish(self, payload, timeout):
        self.published.append(payload)
        self.on_publish(payload)
        return self.result


class CarCommandApiTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 12, tzinfo=timezone.utc)
        self.ticks = 100.0
        self.repository = Mock()
        self.rows = [dict(sensor_field=field, value=value, unit=unit, event_id=f"source-{field}",
                          observed_at=self.now, received_at=self.now) for field, value, unit in (
            ("speed", 100, "km/h"), ("throttle", 70, "%"), ("brake_pressure", 0, "bar"),
            ("engine_temperature", 108, "deg C"), ("tyre_temperature", 115, "deg C"),
            ("battery_charge", 30, "%"))]
        self.repository.latest_car_readings.side_effect = lambda *args: self.rows
        telemetry = TelemetryService(self.repository, utcnow=lambda: self.now)
        self.transport = Transport()
        self.token, self.viewer = secrets.token_hex(24), secrets.token_hex(24)
        self.commands = CarCommandService(telemetry, self.transport, self.token, self.viewer,
                                          clock=lambda: self.ticks, utcnow=lambda: self.now)
        self.client = TestClient(Application(repository=self.repository, car_command_service=self.commands).app)
        self.url = "/api/v1/cars/CAR-01/commands"
        self.headers = {"Authorization": f"Bearer {self.token}"}

    def post(self, action="enable overtake", **kwargs):
        return self.client.post(self.url, headers=kwargs.pop("headers", self.headers),
                                json=kwargs.pop("json", dict(run_id="test-run", command=action)), **kwargs)

    def status(self, command_id, car="CAR-01", run="test-run", headers=None):
        return self.client.get(f"/api/v1/cars/{car}/commands/{command_id}?run_id={run}",
                               headers=headers or self.headers)

    def report(self, record, **overrides):
        payload = dict(event_id="state-event", command_id=record["command_id"], run_id="test-run",
                       device_id="CAR-01", command=record["command"], timestamp=self.now.isoformat(),
                       status="applied", overtake="enabled", acceleration_boost_mps2=0.5,
                       battery_before_pct=30, battery_after_pct=28)
        payload.update(overrides)
        return payload

    def test_permission_checks_do_not_publish_or_read_telemetry(self):
        for headers, expected in (({}, 401), ({"Authorization": "Bearer wrong"}, 401),
                                  ({"Authorization": f"Bearer {self.viewer}"}, 403),
                                  ([("Authorization", f"Bearer {self.token}")] * 2, 401)):
            with self.subTest(expected=expected):
                self.assertEqual(self.post(headers=headers).status_code, expected)
        self.repository.latest_car_readings.assert_not_called()
        self.assertEqual(self.transport.published, [])
        self.commands.operator_token = ""
        self.assertEqual(self.post().status_code, 503)

    def test_stale_and_incomplete_data_are_rejected_without_publication(self):
        self.now += timedelta(seconds=15)
        response = self.post()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["error"]["code"], "stale_data")
        self.now -= timedelta(seconds=15)
        self.rows.pop()
        self.assertEqual(self.post().status_code, 409)
        self.assertEqual(self.transport.published, [])

    def test_rule_denials_and_invalid_requests_do_not_publish(self):
        self.rows[0]["value"] = 99
        self.assertEqual(self.post().json()["error"]["code"], "overtake_ineligible")
        self.rows[3]["value"] = 105
        self.assertEqual(self.post("increase cooling").json()["error"]["code"], "cooling_not_required")
        self.rows[4]["value"] = 95
        self.assertEqual(self.post("show warning").json()["error"]["code"], "warning_not_required")
        for payload in ([], {}, dict(run_id="test-run", command="bad"),
                        dict(run_id="test-run", command="enable overtake", role="operator")):
            self.assertEqual(self.post(json=payload).status_code, 400)
        self.assertEqual(self.post(json=dict(run_id="other-run", command="enable overtake")).status_code, 409)
        self.assertEqual(self.transport.published, [])

    def test_acceptance_is_pending_until_matching_live_report(self):
        response = self.post()
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.headers["cache-control"], "no-store")
        result = response.json()
        command_id = result["command_id"]
        self.assertEqual(result["state"], "pending")
        self.assertIsNone(result["report"])
        self.assertEqual(self.transport.published[0]["event_id"], command_id)
        for overrides in (dict(command_id="unrelated"), dict(run_id="other-run"), dict(device_id="CAR-02"),
                          dict(command="show warning"), dict(timestamp="not-a-time"),
                          dict(acceleration_boost_mps2=999), dict(timestamp=(self.now-timedelta(seconds=1)).isoformat())):
            self.commands.receive(self.report(result, **overrides))
            self.assertEqual(self.status(command_id).json()["state"], "pending")
        self.commands.receive(self.report(result))
        observed = self.status(command_id).json()
        self.assertEqual(observed["state"], "confirmed")
        self.assertEqual(observed["report"]["command_id"], command_id)
        self.assertEqual(observed["report"]["effect"]["battery_after_pct"], 28)
        self.commands.receive(self.report(result, battery_after_pct=0))
        self.assertEqual(self.status(command_id).json(), observed)
        self.assertEqual(self.status(command_id, car="CAR-02").status_code, 404)
        self.assertEqual(self.status(command_id, run="other-run").status_code, 404)
        self.assertEqual(self.status(command_id, headers={"Authorization": f"Bearer {self.viewer}"}).status_code, 200)

    def test_only_one_pending_command_and_timeout_does_not_confirm_late_report(self):
        first = self.post().json()
        self.assertEqual(self.post().json()["error"]["code"], "command_pending")
        self.assertEqual(len(self.transport.published), 1)
        self.ticks += 10
        self.commands.receive(self.report(first))
        self.assertEqual(self.status(first["command_id"]).json()["state"], "timed_out")

    def test_publication_failure_and_disconnection_are_explicit(self):
        self.transport.connected = False
        self.assertEqual(self.post().status_code, 503)
        self.assertEqual(self.transport.published, [])
        self.transport.connected = True
        self.transport.result = False
        self.assertEqual(self.post().json()["error"]["code"], "publication_failed")
        self.assertEqual(len(self.transport.published), 1)

    def test_report_before_lost_broker_ack_proves_application(self):
        self.transport.result = False
        self.transport.on_publish = lambda payload: self.commands.receive(self.report(
            dict(command_id=payload["event_id"], command=payload["command"])))
        response = self.post()
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()["state"], "confirmed")

    def test_cooling_and_no_change_reports_are_not_confused(self):
        result = self.post("increase cooling").json()
        self.commands.receive(self.report(result, cooling="high", engine_before_deg_c=108, engine_after_deg_c=104))
        self.assertEqual(self.status(result["command_id"]).json()["state"], "pending")
        self.commands.receive(self.report(result, cooling="high", engine_before_deg_c=108, engine_after_deg_c=105))
        self.assertEqual(self.status(result["command_id"]).json()["report"]["effect"]["engine_after_deg_c"], 105)
        second = self.post("deactivate overtake").json()
        self.commands.receive(self.report(second, status="no_change"))
        self.assertEqual(self.status(second["command_id"]).json()["state"], "no_change")

    def test_battery_cutoff_confirms_initial_tick_then_disables_next_evaluation(self):
        from car_model import Car

        self.rows[-1]["value"] = 20
        result = self.post().json()
        car = Car("CAR-01", battery_pct=20)
        self.assertTrue(car.enable_overtake())
        boost = car.advance_overtake()
        self.assertEqual(boost, 0.5)
        self.assertEqual(car.battery_pct, 18)
        self.assertTrue(car.overtake_enabled)
        self.commands.receive(self.report(result, battery_before_pct=20, battery_after_pct=18,
                                          overtake="enabled", acceleration_boost_mps2=boost))
        self.assertEqual(self.status(result["command_id"]).json()["state"], "confirmed")
        self.assertEqual(car.advance_overtake(), 0)
        self.assertFalse(car.overtake_enabled)
        self.assertEqual(car.battery_pct, 18)

    def test_applied_deactivation_requires_disabled_state_and_zero_boost(self):
        result = self.post("deactivate overtake").json()
        for fields in (dict(overtake="enabled", acceleration_boost_mps2=0),
                       dict(overtake="disabled", acceleration_boost_mps2=0.5)):
            self.commands.receive(self.report(result, **fields))
            self.assertEqual(self.status(result["command_id"]).json()["state"], "pending")
        self.commands.receive(self.report(result, overtake="disabled", acceleration_boost_mps2=0))
        observed = self.status(result["command_id"]).json()
        self.assertEqual(observed["state"], "confirmed")
        self.assertEqual(observed["report"]["effect"], dict(overtake="disabled", acceleration_boost_mps2=0))

    def test_applied_warning_requires_true_warning_and_out_of_range_temperature(self):
        result = self.post("show warning").json()
        for fields in (dict(tyre_warning=False, tyre_temperature_deg_c=115),
                       dict(tyre_warning=True, tyre_temperature_deg_c=100),
                       dict(tyre_warning=True, tyre_temperature_deg_c="115")):
            self.commands.receive(self.report(result, **fields))
            self.assertEqual(self.status(result["command_id"]).json()["state"], "pending")
        self.commands.receive(self.report(result, tyre_warning=True, tyre_temperature_deg_c=115))
        observed = self.status(result["command_id"]).json()
        self.assertEqual(observed["state"], "confirmed")
        self.assertEqual(observed["report"]["effect"], dict(tyre_warning=True, tyre_temperature_deg_c=115))


class CarMqttTests(unittest.TestCase):
    def test_retained_wrong_topic_and_wrong_run_reports_are_ignored(self):
        connection = Mock()
        connection.connected = Event()
        connection.connected.set()
        with patch.dict(os.environ, {"PUBLIC_MQTT_RUN_ID": "test-run"}):
            adapter = CarMqtt(connection_factory=lambda *args, **kwargs: connection)
        adapter._ready.set()
        received = Mock()
        adapter.start(received)
        payload = dict(run_id="test-run", device_id="CAR-01")
        topic = "128-354/s08/test-run/state/CAR-01"
        for retained, changed_topic, body in (
            (True, topic, payload), (False, topic.replace("CAR-01", "CAR-02"), payload),
            (False, topic, dict(payload, run_id="wrong")), (False, topic, [])):
            adapter._on_message(None, SimpleNamespace(retain=retained, topic=changed_topic, payload=json.dumps(body).encode()))
        received.assert_not_called()
        adapter._on_message(None, SimpleNamespace(retain=False, topic=topic, payload=json.dumps(payload).encode()))
        received.assert_called_once_with(payload)


if __name__ == "__main__":
    unittest.main()
