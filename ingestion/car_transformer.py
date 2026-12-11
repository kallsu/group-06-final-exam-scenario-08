
import json
import os
import re
from datetime import datetime, timezone
from decimal import Decimal

from telemetry_event import CarTelemetryEvent


class CarEventTransformer:
    """Validate and transform car MQTT telemetry."""

    CAR_IDS = {"CAR-01", "CAR-02"}

    SENSORS = {
        "speed": ("speed km/h", "km/h"),
        "throttle": ("throttle %", "%"),
        "brake_pressure": ("brake pressure bar", "bar"),
        "engine_temperature": ("engine temperature deg C", "deg C"),
        "tyre_temperature": ("tyre temperature deg C", "deg C"),
        "battery_charge": ("battery charge %", "%"),
    }

    def __init__(self):
        self.run_id = os.getenv(
            "PUBLIC_MQTT_RUN_ID", "synthetic-run-01"
        )

    def transform(self, topic, payload):
        """Reject invalid messages before database storage."""

        try:
            raw_message = payload.decode("utf-8")
            raw = json.loads(raw_message, parse_float=Decimal)
        except (UnicodeDecodeError, ValueError):
            raise ValueError("Invalid JSON message") from None

        if not isinstance(raw, dict):
            raise ValueError("Expected a JSON object")

        required = {
            "event_id",
            "run_id",
            "device_id",
            "timestamp",
            "sensor_field",
            "value",
            "unit",
        }

        if not required.issubset(raw):
            raise ValueError("Missing required fields")

        event_id = raw["event_id"]

        if (
            not isinstance(event_id, str)
            or not re.fullmatch(
                r"[A-Za-z0-9_-]{1,128}", event_id
            )
        ):
            raise ValueError("Invalid event ID")

        run_id = raw["run_id"]
        car_id = raw["device_id"]

        if run_id != self.run_id:
            raise ValueError("Invalid run ID")

        if not isinstance(car_id, str) or car_id not in self.CAR_IDS:
            raise ValueError("Invalid car ID")

        expected_topic = (
            f"128-354/s08/{run_id}/telemetry/{car_id}"
        )

        if topic != expected_topic:
            raise ValueError("MQTT topic does not match identifiers")

        timestamp = raw["timestamp"]

        if not isinstance(timestamp, str):
            raise ValueError("Invalid timestamp")

        try:
            observed_at = datetime.fromisoformat(timestamp)

            if observed_at.utcoffset() is None:
                raise ValueError("Missing timezone")

            observed_at = observed_at.astimezone(timezone.utc)

        except (ValueError, OverflowError):
            raise ValueError("Invalid timestamp") from None

        sensor_field = raw["sensor_field"]

        if (
            not isinstance(sensor_field, str)
            or sensor_field not in self.SENSORS
        ):
            raise ValueError("Unknown sensor field")

        expected_type, expected_unit = self.SENSORS[sensor_field]

        if (
            "sensor_type" in raw
            and raw["sensor_type"] != expected_type
        ):
            raise ValueError("Invalid sensor type")

        if raw["unit"] != expected_unit:
            raise ValueError("Invalid sensor unit")

        value = raw["value"]

        if type(value) not in (int, float, Decimal):
            raise ValueError("Sensor value must be numeric")

        numeric_value = Decimal(str(value))

        if not numeric_value.is_finite():
            raise ValueError("Sensor value must be finite")

        return CarTelemetryEvent(
            event_id=event_id,
            run_id=run_id,
            car_id=car_id,
            observed_at=observed_at,
            sensor_field=sensor_field,
            numeric_value=numeric_value,
            unit=expected_unit,
            mqtt_topic=topic,
            raw_message=raw_message,
        )
