"""Recurring telemetry and device-side command/tick behavior without a broker."""
import argparse
from contextlib import ExitStack, redirect_stdout
import io
import json
from pathlib import Path
import sys
from threading import RLock
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from car_model import Car
from car_simulator import connect_car, publish_tick, RUN_ID, tick_interval


class FakeClient:
    def __init__(self):
        self.messages = []
        self.online = True

    def is_connected(self):
        return self.online

    def max_queued_messages_set(self, maximum):
        self.queue_limit = maximum

    def publish(self, topic, payload, qos):
        self.messages.append((topic, json.loads(payload), qos))
        return SimpleNamespace(wait_for_publish=lambda timeout: None, is_published=lambda: True)


class CarSimulatorTests(unittest.TestCase):
    def setUp(self):
        self.client = FakeClient()
        self.car = Car("CAR-01", battery_pct=20)
        self.lock, self.command_state = RLock(), {}
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)

        def connection_factory(*args, **kwargs):
            self.receive = kwargs["on_message"]
            return SimpleNamespace(client=self.client, stop=lambda: None,
                                   start=lambda: self.client.on_subscribe())

        with patch("car_simulator.MqttConnection", side_effect=connection_factory):
            connect_car(self.car, self.stack, self.lock, self.command_state)

    def command(self, action="enable overtake", command_id="enable-1", retain=False):
        payload = dict(run_id=RUN_ID, device_id="CAR-01", event_id=command_id, command=action)
        self.receive(self.client, SimpleNamespace(payload=json.dumps(payload).encode(), retain=retain))

    def test_periodic_idle_snapshots_have_six_new_ids_and_preserve_car_values(self):
        publish_tick(self.client, self.car, self.lock, self.command_state)
        first = [body for _, body, _ in self.client.messages]
        publish_tick(self.client, self.car, self.lock, self.command_state)
        second = [body for _, body, _ in self.client.messages[6:]]
        self.assertEqual(len(first), 6)
        self.assertEqual(len(second), 6)
        self.assertEqual(len({body["event_id"] for body in first + second}), 12)
        self.assertEqual([body["value"] for body in first], [body["value"] for body in second])
        self.assertTrue(all(body["device_id"] == "CAR-01" for body in first + second))
        self.assertEqual(self.car.battery_pct, 20)

    def test_initial_twenty_percent_tick_then_automatic_disable_report(self):
        self.command()
        first_report = self.client.messages[0][1]
        self.assertEqual(first_report["status"], "applied")
        self.assertEqual(first_report["overtake"], "enabled")
        self.assertEqual(first_report["battery_after_pct"], 18)
        self.client.messages.clear()
        publish_tick(self.client, self.car, self.lock, self.command_state)
        topic, report, qos = self.client.messages[0]
        self.assertTrue(topic.endswith("state/CAR-01"))
        self.assertEqual(report["status"], "auto_disabled")
        self.assertEqual(report["command_id"], "enable-1")
        self.assertEqual(report["overtake"], "disabled")
        self.assertEqual(report["acceleration_boost_mps2"], 0)
        self.assertEqual(self.car.battery_pct, 18)
        self.assertFalse(self.car.overtake_enabled)
        self.assertEqual(len(self.client.messages), 7)
        self.assertEqual(qos, 1)

    def test_active_ticks_consume_two_until_next_evaluation_disables(self):
        self.car.battery_pct = 24
        self.command()
        self.assertEqual(self.car.battery_pct, 22)
        for expected in (20, 18):
            publish_tick(self.client, self.car, self.lock, self.command_state)
            self.assertEqual(self.car.battery_pct, expected)
            self.assertTrue(self.car.overtake_enabled)
            report = self.client.messages[-7][1]
            self.assertEqual(report["status"], "tick")
            self.assertEqual(report["acceleration_boost_mps2"], 0.5)
        publish_tick(self.client, self.car, self.lock, self.command_state)
        self.assertFalse(self.car.overtake_enabled)
        self.assertEqual(self.car.battery_pct, 18)

    def test_each_broken_guard_disables_only_target_car(self):
        for field, invalid in (("speed_kmh", 99), ("throttle_pct", 69), ("brake_bar", 5), ("battery_pct", 19)):
            with self.subTest(field=field):
                self.car.battery_pct = 30
                self.car.speed_kmh, self.car.throttle_pct, self.car.brake_bar = 100, 70, 0
                self.car.enable_overtake()
                setattr(self.car, field, invalid)
                other = Car("CAR-02", battery_pct=30, overtake_enabled=True)
                publish_tick(self.client, self.car, self.lock, self.command_state)
                self.assertFalse(self.car.overtake_enabled)
                self.assertTrue(other.overtake_enabled)
                self.assertEqual(other.battery_pct, 30)

    def test_duplicate_and_retained_commands_do_not_repeat_effects(self):
        self.command(retain=True)
        self.assertEqual(self.client.messages, [])
        self.command()
        count = len(self.client.messages)
        self.command()
        self.assertEqual(len(self.client.messages), count)
        self.assertEqual(self.car.battery_pct, 18)

    def test_disconnected_tick_does_not_queue_data_or_consume_charge(self):
        self.client.online = False
        self.car.overtake_enabled = True
        self.assertEqual(publish_tick(self.client, self.car, self.lock, self.command_state), [])
        self.assertEqual(self.car.battery_pct, 20)
        self.assertEqual(self.client.messages, [])

    def test_invalid_intervals_are_rejected(self):
        for value in ("0", "-1", "nan", "inf", "10.1", "bad"):
            with self.subTest(value=value), self.assertRaises(argparse.ArgumentTypeError):
                tick_interval(value)
        self.assertEqual(tick_interval("5"), 5)

    def test_stalled_first_car_acknowledgements_do_not_delay_healthy_car(self):
        import car_simulator

        clock, cycles = [0.0], [0]
        times = {"CAR-01": [], "CAR-02": []}

        class Stop:
            def set(self):
                pass

            def wait(self, timeout):
                clock[0] += timeout
                cycles[0] += 1
                return cycles[0] > 2

        class Info:
            def __init__(self, stalled):
                self.stalled = stalled

            def wait_for_publish(self, timeout):
                if self.stalled:
                    clock[0] += timeout

            def is_published(self):
                return not self.stalled

        class TimedClient(FakeClient):
            def __init__(self, car_id):
                super().__init__()
                self.car_id = car_id

            def publish(self, topic, payload, qos):
                if cycles[0] and json.loads(payload).get("sensor_field") == "speed":
                    times[self.car_id].append(clock[0])
                return Info(self.car_id == "CAR-01" and cycles[0] > 0)

        with patch.object(car_simulator, "connect_car", side_effect=lambda car, *args: TimedClient(car.device_id)), \
             patch.object(car_simulator, "Event", Stop), patch.object(car_simulator.signal, "signal"), \
             patch("time.monotonic", side_effect=lambda: clock[0]), \
             patch.object(sys, "argv", ["car_simulator.py", "--listen"]), redirect_stdout(io.StringIO()):
            car_simulator.main()
        self.assertEqual(len(times["CAR-02"]), 2)
        self.assertLessEqual(times["CAR-02"][0], 5.001)
        self.assertLessEqual(times["CAR-02"][1] - times["CAR-02"][0], 5.001)


if __name__ == "__main__":
    unittest.main()
