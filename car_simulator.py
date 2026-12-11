import argparse
import json
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from threading import Event
from uuid import uuid4

from car_model import Car
from mqtt_connection import MqttConnection


RUN_ID = "synthetic-run-01"
TOPIC_PREFIX = f"128-354/s08/{RUN_ID}"

ENGINE_TEMPERATURE = (
    "engine_temperature_deg_c", "engine_temperature", "engine temperature deg C", "deg C"
)
BATTERY_CHARGE = ("battery_pct", "battery_charge", "battery charge %", "%")
SENSORS = (
    ("speed_kmh", "speed", "speed km/h", "km/h"),
    ("throttle_pct", "throttle", "throttle %", "%"),
    ("brake_bar", "brake_pressure", "brake pressure bar", "bar"),
    ENGINE_TEMPERATURE,
    ("tyre_temperature_deg_c", "tyre_temperature", "tyre temperature deg C", "deg C"),
    BATTERY_CHARGE,
)


def publish(client, car, channel, fields):
    payload = {
        "run_id": RUN_ID,
        "event_id": str(uuid4()),
        "device_id": car.device_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        **fields,
    }
    topic = f"{TOPIC_PREFIX}/{channel}/{car.device_id}"
    return client.publish(topic, json.dumps(payload).encode("utf-8"), qos=1)


def publish_reading(client, car, sensor, event_id=None):
    attribute, field, sensor_type, unit = sensor
    return publish(client, car, "telemetry", {
        "sensor_field": field,
        "sensor_type": sensor_type,
        "value": getattr(car, attribute),
        "unit": unit,
        **({"event_id": event_id} if event_id is not None else {}),
    })


def connect_car(car, stack):
    command_topic = f"{TOPIC_PREFIX}/command/{car.device_id}"
    subscribed = Event()
    seen_commands = set()

    def receive_command(client, message):
        try:
            command = json.loads(message.payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return

        if not isinstance(command, dict):
            return
        if command.get("run_id") != RUN_ID or command.get("device_id") != car.device_id:
            return
        action = command.get("command")
        if action not in ("increase cooling", "enable overtake", "deactivate overtake", "show warning"):
            return

        command_id = command.get("event_id")
        if not isinstance(command_id, str) or not command_id.strip():
            return
        if command_id in seen_commands:
            print(f"{car.device_id}: ignored duplicate {command_id}", flush=True)
            return
        seen_commands.add(command_id)

        state = {"command_id": command_id, "command": action}
        changed_sensor = None

        if action == "increase cooling":
            before = car.engine_temperature_deg_c
            applied = car.increase_cooling()
            state.update(
                cooling=car.cooling,
                engine_before_deg_c=before,
                engine_after_deg_c=car.engine_temperature_deg_c,
            )
            if applied:
                changed_sensor = ENGINE_TEMPERATURE
        elif action == "enable overtake":
            was_enabled = car.overtake_enabled
            before = car.battery_pct
            applied = car.enable_overtake()
            acceleration_boost = 0.5 if applied else 0.0
            if applied and not was_enabled:
                acceleration_boost = car.advance_overtake()
                changed_sensor = BATTERY_CHARGE
            state.update(
                overtake="enabled" if car.overtake_enabled else "disabled",
                acceleration_boost_mps2=acceleration_boost,
                battery_before_pct=before,
                battery_after_pct=car.battery_pct,
            )
        elif action == "deactivate overtake":
            applied = car.overtake_enabled
            car.overtake_enabled = False
            state.update(overtake="disabled", acceleration_boost_mps2=0.0)
        else:
            applied = car.show_tyre_warning()
            state.update(
                tyre_warning=car.tyre_warning,
                tyre_temperature_deg_c=car.tyre_temperature_deg_c,
            )

        state["status"] = "applied" if applied else "no_change"
        publish(client, car, "state", state)
        if changed_sensor is not None:
            publish_reading(client, car, changed_sensor)

    connection = MqttConnection(
        client_id=f"s08-{RUN_ID}-{car.device_id}",
        host="127.0.0.1",
        port=11883,
        on_connect=lambda client: client.subscribe(command_topic, qos=1),
        on_message=receive_command,
    )
    connection.client.on_subscribe = lambda *_: subscribed.set()
    connection.start()
    stack.callback(connection.stop)
    if not subscribed.wait(timeout=5):
        raise SystemExit(f"{car.device_id}: could not subscribe to the local MQTT broker.")
    return connection.client


def load_fixture(fixture_id, cars):
    fixture_file = Path(__file__).with_name("fixtures") / "scenario-cases.yml"
    cases = json.loads(fixture_file.read_text(encoding="utf-8"))["fixtures"]
    for case in cases:
        if case["id"] == fixture_id:
            break
    else:
        raise ValueError(f"Unknown fixture: {fixture_id}")

    payload = case["payload"]
    for car in cars:
        if car.device_id == payload.get("device_id"):
            break
    else:
        raise ValueError(f"{fixture_id} must target one of the two cars.")

    value = payload.get("value")
    for attribute, field, _, _ in SENSORS:
        if field == payload.get("sensor_field") and type(value) in (int, float):
            setattr(car, attribute, value)
            return car.device_id, field, payload["event_id"]

    raise ValueError(f"{fixture_id} must contain one numeric sensor reading.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--listen", action="store_true")
    parser.add_argument("--fixture", help="Load a single-reading fixture by ID")
    args = parser.parse_args()

    cars = (Car("CAR-01", engine_temperature_deg_c=108), Car("CAR-02"))
    fixture_reading = None
    if args.fixture:
        try:
            fixture_reading = load_fixture(args.fixture, cars)
        except ValueError as error:
            parser.error(str(error))
        print(f"Loaded fixture {args.fixture}", flush=True)

    with ExitStack() as stack:
        for car in cars:
            client = connect_car(car, stack)
            for sensor in SENSORS:
                event_id = None
                if fixture_reading and fixture_reading[:2] == (car.device_id, sensor[1]):
                    event_id = fixture_reading[2]
                message = publish_reading(client, car, sensor, event_id)
                message.wait_for_publish(timeout=5)
                if not message.is_published():
                    raise SystemExit(f"{car.device_id}: broker did not confirm a reading.")
            print(f"Published six readings from {car.device_id}", flush=True)

        if args.listen:
            print("Waiting for commands. Press Ctrl+C to stop.", flush=True)
            try:
                Event().wait()
            except KeyboardInterrupt:
                pass


if __name__ == "__main__":
    main()
