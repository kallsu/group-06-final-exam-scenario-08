"""Scoped MQTT commands and separate live state subscriptions."""
import json
import os
import re
from threading import Event
import paho.mqtt.client as mqtt
from mqtt_connection import MqttConnection


class CarMqtt:
    def __init__(self, connection_factory=MqttConnection):
        self.run_id = os.getenv("PUBLIC_MQTT_RUN_ID", "synthetic-run-01")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", self.run_id):
            raise ValueError("Invalid car MQTT run ID")
        self.prefix = f"128-354/s08/{self.run_id}"
        self._ready = Event()
        self._receive = lambda report: None
        self.connection = connection_factory(f"s08-{self.run_id}-backend-control", self._on_connect, self._on_message,
            host=os.getenv("PUBLIC_MQTT_HOST", "public-broker"), port=int(os.getenv("PUBLIC_MQTT_PORT", "1883")))
        self.connection.client.on_subscribe = self._on_subscribe

    @property
    def connected(self):
        return self.connection.connected.is_set() and self._ready.is_set()

    def start(self, receive):
        self._receive = receive
        self.connection.start()

    def stop(self):
        self._ready.clear()
        self.connection.stop()

    def _on_connect(self, client):
        self._ready.clear()
        client.subscribe(f"{self.prefix}/state/+", qos=1)

    def _on_subscribe(self, client, userdata, mid, reason_codes, properties):
        if reason_codes and all(not code.is_failure for code in reason_codes):
            self._ready.set()

    def _on_message(self, client, message):
        if message.retain or not self.connected or len(message.payload) > 16384:
            return
        try:
            report = json.loads(message.payload)
            if (type(report) is dict and report.get("device_id") in ("CAR-01", "CAR-02")
                    and report.get("run_id") == self.run_id
                    and message.topic == f"{self.prefix}/state/{report['device_id']}"):
                self._receive(report)
        except (ValueError, TypeError, UnicodeDecodeError):
            return

    def publish(self, payload, timeout=2):
        if not self.connected:
            return False
        result = self.connection.client.publish(f"{self.prefix}/command/{payload['device_id']}",
                                                json.dumps(payload), qos=1, retain=False)
        if result.rc != mqtt.MQTT_ERR_SUCCESS:
            return False
        result.wait_for_publish(timeout=timeout)
        return result.is_published()
