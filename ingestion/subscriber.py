
import json
import logging
import os
import re
from queue import Full
from uuid import UUID

import paho.mqtt.client as mqtt

from message_trace import MessageTrace
from car_transformer import CarEventTransformer


class Subscriber:
    """Receive Gateway and car telemetry messages."""

    def __init__(self, host, port, queue, store, transformer, index, subscribers):
        self.host, self.port, self.queue = host, port, queue
        self.store, self.transformer = store, transformer

        run_id = os.getenv("PUBLIC_MQTT_RUN_ID")
        namespace = f"iot-class/{run_id}/gw" if run_id else "my-house/gw"

        self.car_transformer = CarEventTransformer()
        self.car_prefix = (
            f"128-354/s08/{self.car_transformer.run_id}/telemetry/"
        )

        client_id = f"s08-{self.car_transformer.run_id}-ingestion-{index}"

        self.client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=client_id,
        )

        self.client.on_connect = self.on_connect
        self.client.on_message = self.on_message

        self.topic = (
            f"$share/ingestion/{namespace}/out"
            if subscribers > 1
            else f"{namespace}/out"
        )

        self.car_topic = (
            f"$share/ingestion/{self.car_prefix}+"
            if subscribers > 1
            else f"{self.car_prefix}+"
        )

    def on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            logging.error("MQTT connection failed: %s", reason_code)
            return

        client.subscribe(self.topic, qos=1)
        client.subscribe(self.car_topic, qos=1)

        logging.info("Subscribed to %s", self.topic)
        logging.info("Subscribed to %s", self.car_topic)

    def on_message(self, client, userdata, message):
        if message.topic.startswith(self.car_prefix):
            self.on_car_message(message)
            return

        try:
            raw = json.loads(message.payload)
        except (UnicodeDecodeError, json.JSONDecodeError):
            raw = None

        if isinstance(raw, dict) and raw.get("type") in (
            "status",
            "status_snapshot",
            "command_sent",
            "error",
        ):
            return

        event_id, trace_id = None, None

        if isinstance(raw, dict):
            try:
                event_id = str(UUID(str(raw.get("event_id"))))
            except (ValueError, TypeError):
                pass

            try:
                trace_id = UUID(str(raw.get("trace_id")))
            except (ValueError, TypeError):
                pass

        device_id = (
            raw.get("device_id")
            if isinstance(raw, dict)
            and isinstance(raw.get("device_id"), str)
            else None
        )

        trace = MessageTrace(event_id, trace_id, device_id, raw)
        trace.record(self.store, "mqtt_received", "succeeded")

        try:
            self.transformer.validate(raw)
        except (ValueError, TypeError) as exc:
            trace.record(
                self.store,
                "message_rejected",
                "rejected",
                error=exc,
            )
            return

        trace.record(self.store, "message_validated", "succeeded")
        self.enqueue(raw, trace)

    def on_car_message(self, message):
        """Validate car telemetry before database storage."""

        event_id = None
        device_id = None

        try:
            raw = json.loads(message.payload)

            if isinstance(raw, dict):
                candidate = raw.get("event_id")

                if (
                    isinstance(candidate, str)
                    and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", candidate)
                ):
                    event_id = candidate

                candidate = raw.get("device_id")

                if isinstance(candidate, str) and candidate in (
                    "CAR-01", "CAR-02"
                ):
                    device_id = candidate

        except (UnicodeDecodeError, ValueError):
            pass

        trace = MessageTrace(event_id, None, device_id, None)
        trace.record(self.store, "mqtt_received", "succeeded")

        try:
            event = self.car_transformer.transform(
                message.topic,
                message.payload,
            )

        except ValueError as exc:
            trace.record(
                self.store,
                "message_rejected",
                "rejected",
                error=exc,
            )
            return

        except (TypeError, OverflowError, ArithmeticError):
            trace.record(
                self.store,
                "message_rejected",
                "rejected",
                error=ValueError("Invalid car telemetry"),
            )
            return

        trace.event_id = event.event_id
        trace.device_id = event.car_id

        trace.record(self.store, "message_validated", "succeeded")
        self.enqueue(event, trace)

    def enqueue(self, event, trace):
        """Send validated telemetry to the existing worker queue."""

        try:
            with trace.lock:
                trace.mark_enqueued()
                self.queue.put_nowait((event, trace))
                trace.record(
                    self.store,
                    "queue_enqueued",
                    "succeeded",
                )

        except Full:
            trace.record(
                self.store,
                "queue_enqueue_failed",
                "failed",
                error=RuntimeError("Telemetry queue is full"),
            )

    def run(self):
        """Run the subscriber network loop."""

        self.client.connect_async(
            self.host,
            self.port,
            keepalive=60,
        )

        self.client.loop_forever(retry_first_connection=True)
