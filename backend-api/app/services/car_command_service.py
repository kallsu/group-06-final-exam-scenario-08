"""Authorised, run-scoped car commands with bounded, live report correlation."""
from datetime import datetime, timedelta, timezone
from hmac import compare_digest
import math
import os
import re
from threading import RLock
import time
from uuid import uuid4

from app.entities.registration import RegistrationError


class CarCommandService:
    TIMEOUT_SECONDS = 10
    HISTORY_LIMIT = 512
    ACTIONS = {"enable overtake", "deactivate overtake", "increase cooling", "show warning"}

    def __init__(self, telemetry, transport, operator_token=None, viewer_token=None,
                 clock=time.monotonic, utcnow=None):
        self.telemetry, self.transport = telemetry, transport
        self.operator_token = operator_token if operator_token is not None else os.getenv("CAR_OPERATOR_TOKEN", "")
        self.viewer_token = viewer_token if viewer_token is not None else os.getenv("CAR_VIEWER_TOKEN", "")
        self.clock = clock
        self.utcnow = utcnow or (lambda: datetime.now(timezone.utc))
        self._lock, self._commands = RLock(), {}

    def authorize(self, headers, write=False):
        if not self.operator_token:
            raise RegistrationError(503, "control_unconfigured", "Car operator access is not configured.")
        parts = headers[0].split() if len(headers) == 1 else []
        if len(parts) != 2 or parts[0].lower() != "bearer" or len(parts[1]) > 256:
            raise RegistrationError(401, "unauthenticated", "A valid bearer token is required.")
        token = parts[1].encode("utf-8")
        if compare_digest(token, self.operator_token.encode("utf-8")):
            return
        if self.viewer_token and compare_digest(token, self.viewer_token.encode("utf-8")):
            if not write:
                return
            raise RegistrationError(403, "forbidden", "Viewer access cannot send car commands.")
        raise RegistrationError(401, "unauthenticated", "A valid bearer token is required.")

    def start(self):
        self.transport.start(self.receive)

    def stop(self):
        self.transport.stop()

    def _expire(self):
        for record in self._commands.values():
            if record["state"] == "pending" and self.clock() - record["started"] >= self.TIMEOUT_SECONDS:
                record["state"] = "timed_out"

    def _public(self, record):
        return {key: value for key, value in record.items() if key != "started"}

    def command(self, car_id, payload):
        if type(payload) is not dict or set(payload) != {"run_id", "command"}:
            raise RegistrationError(400, "invalid_request", "Expected exactly run_id and command.")
        run_id, action = payload["run_id"], payload["command"]
        if (type(run_id) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", run_id)
                or type(action) is not str or action not in self.ACTIONS):
            raise RegistrationError(400, "invalid_request", "Invalid run ID or car command.")
        if run_id != self.transport.run_id:
            raise RegistrationError(409, "run_mismatch", "Command run does not match the configured simulator run.")
        saved = self.telemetry.latest_car_readings(run_id, car_id)
        if saved is None or not saved["data_fresh"]:
            raise RegistrationError(409, "stale_data", "Fresh readings from all six sensors are required.")
        if action == "enable overtake" and not saved["overtake"]["eligible"]:
            raise RegistrationError(409, "overtake_ineligible", "The four overtake conditions are not all satisfied.")
        if action == "increase cooling" and not saved["cooling_required"]:
            raise RegistrationError(409, "cooling_not_required", "The saved engine temperature does not require cooling.")
        if action == "show warning" and not saved["tyre_warning"]:
            raise RegistrationError(409, "warning_not_required", "The saved tyre temperature is within range.")
        if not self.transport.connected:
            raise RegistrationError(503, "control_unavailable", "Car messaging is not ready.")
        with self._lock:
            self._expire()
            if any(r["car_id"] == car_id and r["run_id"] == run_id and r["state"] == "pending"
                   for r in self._commands.values()):
                raise RegistrationError(409, "command_pending", "Wait for the pending car command.")
            if len(self._commands) >= self.HISTORY_LIMIT:
                terminal = next((key for key, row in self._commands.items() if row["state"] != "pending"), None)
                if terminal is None:
                    raise RegistrationError(503, "control_unavailable", "Command history is temporarily full.")
                del self._commands[terminal]
            command_id = str(uuid4())
            record = dict(command_id=command_id, run_id=run_id, car_id=car_id, command=action,
                          state="pending", requested_at=self.utcnow(), started=self.clock(), report=None,
                          source_event_ids={field: reading["event_id"] for field, reading in saved["readings"].items()})
            self._commands[command_id] = record
        # Register before publishing: live state can arrive before the broker ACK.
        try:
            published = self.transport.publish(dict(event_id=command_id, run_id=run_id,
                                                    device_id=car_id, command=action), timeout=2)
        except Exception:
            published = False
        with self._lock:
            if not published and record["state"] == "pending":
                record["state"] = "publication_failed"
                raise RegistrationError(503, "publication_failed", "The car command could not be acknowledged.")
            return self._public(record)

    def status(self, car_id, run_id, command_id):
        with self._lock:
            self._expire()
            record = self._commands.get(command_id)
            if record is None or record["car_id"] != car_id or record["run_id"] != run_id:
                raise RegistrationError(404, "command_not_found", "Command not found for this car and run.")
            return self._public(record)

    @staticmethod
    def _effect(report, action):
        def number(key):
            value = report.get(key)
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError("Invalid effect")
            return value

        if action == "increase cooling":
            before, after = number("engine_before_deg_c"), number("engine_after_deg_c")
            if report.get("cooling") != "high" or before <= 105 or not math.isclose(after, before - 3):
                raise ValueError("Invalid cooling effect")
            return dict(cooling="high", engine_before_deg_c=before, engine_after_deg_c=after)
        if action == "enable overtake":
            before, after = number("battery_before_pct"), number("battery_after_pct")
            boost = number("acceleration_boost_mps2")
            if (report.get("overtake") != "enabled" or boost != 0.5 or before < 20
                    or not (math.isclose(after, before - 2) or math.isclose(after, before))):
                raise ValueError("Invalid overtake effect")
            return dict(overtake="enabled", acceleration_boost_mps2=boost,
                        battery_before_pct=before, battery_after_pct=after)
        if action == "deactivate overtake":
            if report.get("overtake") != "disabled" or number("acceleration_boost_mps2") != 0:
                raise ValueError("Invalid deactivation effect")
            return dict(overtake="disabled", acceleration_boost_mps2=0)
        temperature = number("tyre_temperature_deg_c")
        if report.get("tyre_warning") is not True or 80 <= temperature <= 110:
            raise ValueError("Invalid warning effect")
        return dict(tyre_warning=True, tyre_temperature_deg_c=temperature)

    def receive(self, report):
        """Admit one matching live report; ignore invalid, late or repeated reports."""
        if type(report) is not dict or not self.transport.connected:
            return
        with self._lock:
            self._expire()
            command_id = report.get("command_id")
            if type(command_id) is not str:
                return
            record = self._commands.get(command_id)
            if (record is None or record["state"] != "pending"
                    or report.get("run_id") != record["run_id"]
                    or report.get("device_id") != record["car_id"]
                    or report.get("command") != record["command"]):
                return
            try:
                reported_at = datetime.fromisoformat(report["timestamp"])
                if (reported_at.utcoffset() is None or reported_at < record["requested_at"]
                        or reported_at > self.utcnow() + timedelta(seconds=5)):
                    return
                if type(report.get("event_id")) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", report["event_id"]):
                    return
                reported_status = report.get("status")
                if reported_status not in ("applied", "no_change"):
                    return
                effect = self._effect(report, record["command"]) if reported_status == "applied" else None
            except (KeyError, TypeError, ValueError, OverflowError):
                return
            record["report"] = dict(event_id=report["event_id"], command_id=command_id,
                                    timestamp=reported_at, status=reported_status, effect=effect)
            record["state"] = "confirmed" if reported_status == "applied" else "no_change"
