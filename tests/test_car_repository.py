"""Optional real SQL checks in a newly-created, automatically-removed schema.

Set CAR_TEST_DATABASE_URL only for a disposable test database. Tests never use
the public schema or existing application tables.
"""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend-api"))

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo
from app.data.telemetry_repository import TelemetryRepository


@unittest.skipUnless(os.getenv("CAR_TEST_DATABASE_URL"), "Requires an isolated CAR_TEST_DATABASE_URL")
class CarRepositoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.database_url = os.environ["CAR_TEST_DATABASE_URL"]
        cls.schema = "s08_car_test_" + uuid4().hex
        with psycopg.connect(cls.database_url, autocommit=True) as conn:
            conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(cls.schema)))
        cls.addClassCleanup(cls.remove_schema)
        cls.scoped_url = make_conninfo(cls.database_url, options=f"-csearch_path={cls.schema}")
        root = Path(__file__).resolve().parents[1]
        with psycopg.connect(cls.scoped_url, autocommit=True) as conn:
            conn.execute((root / "database/init.sql").read_text(encoding="utf-8"))
            conn.execute((root / "database/car_telemetry.sql").read_text(encoding="utf-8"))

    @classmethod
    def remove_schema(cls):
        if not re.fullmatch(r"s08_car_test_[0-9a-f]{32}", cls.schema):
            raise RuntimeError("Refusing to remove an unexpected schema")
        with psycopg.connect(cls.database_url, autocommit=True) as conn:
            conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(cls.schema)))

    def setUp(self):
        with patch.dict(os.environ, {"DATABASE_URL": self.scoped_url}):
            self.repository = TelemetryRepository()
        self.base = datetime(2026, 12, 12, 12, tzinfo=timezone.utc)
        with psycopg.connect(self.scoped_url) as conn:
            conn.execute("TRUNCATE car_telemetry_events, car_raw_events")

    def seed(self, event_id, value, at, *, field="engine_temperature", unit="deg C",
             car="CAR-01", run="run-a", received=None):
        topic = f"128-354/s08/{run}/telemetry/{car}"
        raw = json.dumps(dict(event_id=event_id, run_id=run, device_id=car,
                              sensor_field=field, value=value, unit=unit, timestamp=at.isoformat()))
        with psycopg.connect(self.scoped_url) as conn:
            conn.execute("""INSERT INTO car_raw_events
                (event_id,run_id,car_id,observed_at,mqtt_topic,raw_message)
                VALUES (%s,%s,%s,%s,%s,%s)""", (event_id, run, car, at, topic, raw))
            conn.execute("""INSERT INTO car_telemetry_events
                (event_id,run_id,car_id,sensor_field,numeric_value,unit,observed_at,received_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                (event_id, run, car, field, value, unit, at, received or at))

    def test_latest_selection_is_per_sensor_car_run_and_observation_not_arrival(self):
        later = self.base + timedelta(seconds=1)
        self.seed("old", 95, self.base)
        self.seed("a-new", 107.25, later)
        self.seed("z-new", 108, later)
        self.seed("late-old", 99, self.base, received=later+timedelta(seconds=2))
        self.seed("other-run", 70, later+timedelta(seconds=5), run="run-b")
        self.seed("other-car", 80, later+timedelta(seconds=5), car="CAR-02")
        self.seed("speed", 200, later+timedelta(seconds=5), field="speed", unit="km/h")
        engine = self.repository.latest_car_engine_temperature("run-a", "CAR-01")
        self.assertEqual(engine["event_id"], "z-new")
        self.assertEqual(engine["engine_temperature"], 108)
        self.seed("0-received-later", 109, later, received=later+timedelta(seconds=1))
        self.assertEqual(self.repository.latest_car_engine_temperature("run-a", "CAR-01")["event_id"], "0-received-later")
        readings = self.repository.latest_car_readings("run-a", "CAR-01")
        self.assertEqual({row["sensor_field"]: row["event_id"] for row in readings},
                         dict(engine_temperature="0-received-later", speed="speed"))
        self.assertEqual(self.repository.latest_car_engine_temperature("absent", "CAR-01"), None)

    def test_history_bounds_order_pages_and_scope_use_actual_sql(self):
        self.seed("before", 90, self.base-timedelta(seconds=1))
        self.seed("a", 100, self.base)
        self.seed("c", 102, self.base+timedelta(seconds=1))
        self.seed("b", 101, self.base+timedelta(seconds=1))
        end = self.base+timedelta(seconds=2)
        self.seed("end-excluded", 105, end)
        self.seed("other-car", 80, self.base, car="CAR-02")
        self.seed("other-run", 70, self.base, run="run-b")
        self.seed("speed", 200, self.base, field="speed", unit="km/h")
        page, count = self.repository.car_history("run-a", "CAR-01", "engine_temperature", self.base, end, 2, 0)
        self.assertEqual(count, 3)
        self.assertEqual([row["event_id"] for row in page], ["a", "b"])
        next_page, next_count = self.repository.car_history("run-a", "CAR-01", "engine_temperature", self.base, end, 2, 2)
        self.assertEqual(next_count, count)
        self.assertEqual([row["event_id"] for row in next_page], ["c"])
        all_sensors, count = self.repository.car_history("run-a", "CAR-01", None, self.base, end, 100, 0)
        self.assertEqual(count, 4)
        self.assertEqual({row["sensor_field"] for row in all_sensors}, {"speed", "engine_temperature"})

    def test_run_filter_is_bound_data_and_reads_do_not_change_records(self):
        self.seed("source", 108, self.base)
        rows, count = self.repository.car_history("run-a' OR true --", "CAR-01", None,
                                                   self.base, self.base+timedelta(minutes=1), 100, 0)
        self.assertEqual((rows, count), ([], 0))
        rows, count = self.repository.car_history("run-a", "CAR-01", None,
                                                   self.base, self.base+timedelta(minutes=1), 100, 0)
        self.assertEqual(count, 1)
        self.assertEqual(rows[0]["event_id"], "source")
        self.assertEqual(rows[0]["value"], 108)


if __name__ == "__main__":
    unittest.main()
