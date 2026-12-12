import json
import logging

from psycopg.types.json import Jsonb


class Database:
    """Persist telemetry and append-only trace records using a shared pool."""

    def __init__(self, pool):
        self.pool = pool
        self.logger = logging.getLogger("ingestion")

    def record_stage(self, row):
        """Log every stage and attempt to persist it without hiding outages."""
        level = logging.WARNING if row["outcome"] in ("rejected", "duplicate") else logging.ERROR if row["outcome"] == "failed" else logging.INFO
        self.logger.log(level, json.dumps({k: str(v) if v is not None else None for k, v in row.items() if k not in ("details",)}))
        try:
            with self.pool.connection() as conn:
                conn.execute("""INSERT INTO ingestion_trace_events
                    (trace_id,event_id,stage,outcome,occurred_at,device_id,worker_name,duration_ms,error_type,error_message,details)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (row["trace_id"], row["event_id"], row["stage"], row["outcome"], row["occurred_at"], row["device_id"], row["worker_name"], row["duration_ms"], row["error_type"], row["error_message"], Jsonb(row["details"])))
        except Exception as exc:
            self.logger.error("Trace persistence unavailable at stage %s (%s)", row["stage"], type(exc).__name__)

    def insert(self, event):
        """Commit one reading and return false for an existing event ID."""
        columns = "event_id,device_id,metric,observed_at,numeric_value,boolean_value,unit,raw_event"
        values = [event.event_id, event.device_id, event.metric, event.observed_at, event.numeric_value, event.boolean_value, event.unit, Jsonb(event.raw_event)]
        if event.received_at is not None:
            columns += ",received_at"
            values.append(event.received_at)
        placeholders = ",".join(["%s"] * len(values))
        # The connection context commits before this method reports success.
        with self.pool.connection() as conn:
            result = conn.execute(f"INSERT INTO telemetry_events ({columns}) VALUES ({placeholders}) ON CONFLICT (event_id) DO NOTHING", values)
            inserted = result.rowcount == 1
        return inserted
    
    def insert_car_raw(self, event):
        """Commit the original accepted MQTT message."""
        with self.pool.connection() as conn:
            result = conn.execute(
                """
                INSERT INTO car_raw_events (
                    event_id, run_id, car_id,
                    observed_at, mqtt_topic, raw_message
                )
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (event_id) DO NOTHING
                """,
                (
                    event.event_id,
                    event.run_id,
                    event.car_id,
                    event.observed_at,
                    event.mqtt_topic,
                    event.raw_message,
                ),
            )
            inserted = result.rowcount == 1

        return inserted

    def insert_car_processed(self, event):
        """Commit the validated numeric reading separately."""
        with self.pool.connection() as conn:
            result = conn.execute(
                """
                INSERT INTO car_telemetry_events (
                    event_id, run_id, car_id,
                    observed_at, sensor_field,
                    numeric_value, unit
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (event_id) DO NOTHING
                """,
                (
                    event.event_id,
                    event.run_id,
                    event.car_id,
                    event.observed_at,
                    event.sensor_field,
                    event.numeric_value,
                    event.unit,
                ),
            )
            inserted = result.rowcount == 1

        return inserted

    def insert_car(self, event):
        """Store raw data first, then processed data."""
        raw_inserted = self.insert_car_raw(event)

        if not raw_inserted:
            return False

        return self.insert_car_processed(event)
    
    def get_raw_event(self, event_id):
        """Retrieve an original accepted MQTT message."""
        with self.pool.connection() as conn:
            result = conn.execute(
                "SELECT * FROM car_raw_events WHERE event_id = %s",
                (event_id,),
            )
            return result.fetchone()

    def get_processed_event(self, event_id):
        """Retrieve a processed reading by event ID."""
        with self.pool.connection() as conn:
            result = conn.execute(
                "SELECT * FROM car_telemetry_events WHERE event_id = %s",
                (event_id,),
            )
            return result.fetchone()

    def get_latest_readings(self, run_id, car_id):
        """Retrieve the latest reading for each sensor."""
        with self.pool.connection() as conn:
            result = conn.execute(
                """
                SELECT DISTINCT ON (sensor_field)
                    event_id, run_id, car_id, sensor_field,
                    numeric_value, unit, observed_at
                FROM car_telemetry_events
                WHERE run_id = %s AND car_id = %s
                ORDER BY sensor_field, observed_at DESC,
                         received_at DESC, event_id DESC
                """,
                (run_id, car_id),
            )
            return result.fetchall()

    def get_reading_history(
        self, run_id, car_id, sensor_field, limit=100
    ):
        """Retrieve recent readings for one car sensor."""
        with self.pool.connection() as conn:
            result = conn.execute(
                """
                SELECT event_id, run_id, car_id, sensor_field,
                       numeric_value, unit, observed_at
                FROM car_telemetry_events
                WHERE run_id = %s
                  AND car_id = %s
                  AND sensor_field = %s
                ORDER BY observed_at DESC,
                         received_at DESC, event_id DESC
                LIMIT %s
                """,
                (run_id, car_id, sensor_field, limit),
            )
            return result.fetchall()


