import argparse
import json
import math
import os
import re
import signal
import time
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from threading import Event, RLock
from uuid import uuid4

from car_model import Car
from mqtt_connection import MqttConnection


RUN_ID = os.getenv("PUBLIC_MQTT_RUN_ID", "synthetic-run-01")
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


def connect_car(car, stack, lock=None, command_state=None):
    """Use the same per-car lock for commands and periodic simulation ticks."""
    lock = lock if lock is not None else RLock()
    command_state = command_state if command_state is not None else {}
    command_topic = f"{TOPIC_PREFIX}/command/{car.device_id}"
    subscribed = Event()
    seen_commands = set()

    def handle_command(client, message):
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
            command_state["overtake_command_id"] = command_id if applied else None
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
            command_state["overtake_command_id"] = None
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

    def receive_command(client, message):
        if getattr(message, "retain", False):
            return
        # publish() queues messages without waiting for ACKs on Paho's callback thread.
        with lock:
            handle_command(client, message)

    connection = MqttConnection(
        client_id=f"s08-{RUN_ID}-{car.device_id}",
        host=os.getenv("CAR_MQTT_HOST", "127.0.0.1"),
        port=int(os.getenv("CAR_MQTT_PORT", "11883")),
        on_connect=lambda client: client.subscribe(command_topic, qos=1),
        on_message=receive_command,
    )
    connection.client.on_subscribe = lambda *_: subscribed.set()
    connection.client.max_queued_messages_set(256)
    connection.start()
    stack.callback(connection.stop)
    if not subscribed.wait(timeout=5):
        raise SystemExit(f"{car.device_id}: could not subscribe to the local MQTT broker.")
    return connection.client


def publish_tick(client, car, lock, command_state):
    """Advance one connected car and queue an internally consistent six-reading snapshot."""
    if not client.is_connected():
        return []
    with lock:
        was_enabled = car.overtake_enabled
        before = car.battery_pct
        boost = car.advance_overtake()
        messages = []
        if was_enabled:
            messages.append(publish(client, car, "state", dict(
                command_id=command_state.get("overtake_command_id"), command="enable overtake",
                status="tick" if car.overtake_enabled else "auto_disabled",
                overtake="enabled" if car.overtake_enabled else "disabled",
                acceleration_boost_mps2=boost, battery_before_pct=before,
                battery_after_pct=car.battery_pct,
            )))
        messages.extend(publish_reading(client, car, sensor) for sensor in SENSORS)
        return messages


def tick_interval(value):
    try:
        interval = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError("Interval must be a number.") from None
    if not math.isfinite(interval) or not 0 < interval <= 10:
        raise argparse.ArgumentTypeError("Interval must be greater than 0 and at most 10 seconds.")
    return interval


def wait_for_acknowledgements(messages, budget):
    """Share one bounded ACK budget across both cars, outside their locks."""
    deadline = time.monotonic() + budget
    try:
        for message in messages:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            message.wait_for_publish(timeout=remaining)
        return all(message.is_published() for message in messages)
    except (RuntimeError, ValueError, OSError):
        return False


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
    parser.add_argument("--interval", type=tick_interval, default=5.0,
                        help="Seconds between telemetry/ticks with --listen (default 5; maximum 10).")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", RUN_ID):
        parser.error("PUBLIC_MQTT_RUN_ID must be 1–128 letters, digits, underscores or hyphens.")
    stopped = Event()
    signal.signal(signal.SIGTERM, lambda *_: stopped.set())

    cars = (Car("CAR-01", engine_temperature_deg_c=108), Car("CAR-02"))
    fixture_reading = None
    if args.fixture:
        try:
            fixture_reading = load_fixture(args.fixture, cars)
        except ValueError as error:
            parser.error(str(error))
        print(f"Loaded fixture {args.fixture}", flush=True)

    with ExitStack() as stack:
        sessions = []
        for car in cars:
            lock, command_state = RLock(), {}
            client = connect_car(car, stack, lock, command_state)
            sessions.append((client, car, lock, command_state))
            messages = []
            with lock:
                for sensor in SENSORS:
                    event_id = None
                    if fixture_reading and fixture_reading[:2] == (car.device_id, sensor[1]):
                        event_id = fixture_reading[2]
                    messages.append(publish_reading(client, car, sensor, event_id))
            for message in messages:
                message.wait_for_publish(timeout=5)
                if not message.is_published():
                    raise SystemExit(f"{car.device_id}: broker did not confirm a reading.")
            print(f"Published six readings from {car.device_id}", flush=True)

        if args.listen:
            print(f"Publishing both cars every {args.interval:g}s and listening for commands. Press Ctrl+C to stop.", flush=True)
            try:
                next_tick = time.monotonic() + args.interval
                while not stopped.wait(max(0, next_tick - time.monotonic())):
                    messages = []
                    for client, car, lock, command_state in sessions:
                        messages.extend(publish_tick(client, car, lock, command_state))
                    # Queue both cars before waiting; one broken link cannot delay the other.
                    if not wait_for_acknowledgements(messages, min(2, args.interval)):
                        print("Telemetry acknowledgement pending; continuing scheduled ticks.", flush=True)
                    next_tick += args.interval
                    if next_tick <= time.monotonic():
                        # Skip missed slots instead of spending charge in catch-up bursts.
                        next_tick = time.monotonic() + args.interval
            except KeyboardInterrupt:
                pass


if __name__ == "__main__":
    main()
