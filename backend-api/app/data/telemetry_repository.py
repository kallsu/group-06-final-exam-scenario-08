import logging
import os
import psycopg
from psycopg.rows import dict_row


class TelemetryRepository:
    """Read telemetry and trace rows using parameterised PostgreSQL queries."""
    def __init__(self):
        self.url = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@postgres:5432/postgres")
        if not os.getenv("DATABASE_URL"):
            logging.warning("DATABASE_URL is missing; using the local Compose default")

    def _connection(self):
        return psycopg.connect(self.url, row_factory=dict_row, connect_timeout=5)

    def health(self):
        """Check database connectivity."""
        with self._connection() as conn:
            conn.execute("SELECT 1")

    def latest_car_engine_temperature(self, run_id, car_id):
        """Read the newest stored engine reading within one car and run."""
        with self._connection() as conn:
            return conn.execute("""
                SELECT event_id, run_id, car_id, numeric_value AS engine_temperature,
                       unit, observed_at, received_at
                FROM car_telemetry_events
                WHERE run_id = %s AND car_id = %s
                  AND sensor_field = 'engine_temperature'
                ORDER BY observed_at DESC, received_at DESC, event_id DESC
                LIMIT 1
                """, (run_id, car_id)).fetchone()

    def latest_car_readings(self, run_id, car_id):
        """Select each sensor's latest saved reading, scoped to one run and car."""
        with self._connection() as conn:
            return conn.execute("""
                SELECT DISTINCT ON (sensor_field)
                       sensor_field, event_id, numeric_value AS value,
                       unit, observed_at, received_at
                FROM car_telemetry_events
                WHERE run_id = %s AND car_id = %s
                ORDER BY sensor_field, observed_at DESC, received_at DESC, event_id DESC
                """, (run_id, car_id)).fetchall()

    def car_history(self, run_id, car_id, sensor_field, start, end, limit, offset):
        """Read one ordered history page and count from the same SQL snapshot."""
        where = " WHERE run_id = %s AND car_id = %s AND observed_at >= %s AND observed_at < %s"
        values = [run_id, car_id, start, end]
        if sensor_field is not None:
            where += " AND sensor_field = %s"
            values.append(sensor_field)
        with self._connection() as conn:
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            total = conn.execute("SELECT count(*) AS n FROM car_telemetry_events" + where, values).fetchone()["n"]
            rows = conn.execute("""SELECT event_id, run_id, car_id, sensor_field,
                                          numeric_value AS value, unit, observed_at, received_at
                                   FROM car_telemetry_events""" + where +
                                " ORDER BY observed_at ASC, event_id ASC LIMIT %s OFFSET %s",
                                [*values, limit, offset]).fetchall()
        return rows, total

    def _where(self, filters, time_column):
        # Column names come from a fixed server-side allowlist, never from SQL input.
        clauses, values = [], []
        for key, value in filters.items():
            if value is None:
                continue
            column = time_column if key in ("start", "end") else key
            if column not in {"device_id", "metric", "trace_id", "event_id", "stage", "outcome", "observed_at", "occurred_at"}:
                raise ValueError("Unsupported filter")
            operator = ">=" if key == "start" else "<" if key == "end" else "="
            clauses.append(f"{column} {operator} %s")
            values.append(value)
        return (" WHERE " + " AND ".join(clauses) if clauses else ""), values

    def history(self, filters, limit, offset):
        """Return a stable page and the matching count."""
        where, args = self._where(filters, "observed_at")
        columns = "event_id, device_id, metric, observed_at, received_at, numeric_value, boolean_value, unit"
        with self._connection() as conn:
            # Repeatable read keeps the count and page consistent during inserts.
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            total = conn.execute("SELECT count(*) AS n FROM telemetry_events" + where, args).fetchone()["n"]
            rows = conn.execute("SELECT " + columns + " FROM telemetry_events" + where + " ORDER BY observed_at ASC, event_id ASC LIMIT %s OFFSET %s", [*args, limit, offset]).fetchall()
        return rows, total

    def latest(self, filters):
        """Return the newest reading for each device and metric."""
        where, args = self._where(filters, "observed_at")
        with self._connection() as conn:
            return conn.execute("SELECT DISTINCT ON (device_id, metric) device_id, metric, observed_at, numeric_value, boolean_value, unit FROM telemetry_events" + where + " ORDER BY device_id, metric, observed_at DESC, event_id DESC", args).fetchall()

    def traces(self, filters, limit, offset):
        """Return newest trace stages and the matching count."""
        where, args = self._where(filters, "occurred_at")
        with self._connection() as conn:
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            total = conn.execute("SELECT count(*) AS n FROM ingestion_trace_events" + where, args).fetchone()["n"]
            rows = conn.execute("SELECT trace_event_id, trace_id, event_id, stage, outcome, occurred_at, device_id, worker_name, duration_ms, error_type, error_message, details FROM ingestion_trace_events" + where + " ORDER BY occurred_at DESC, trace_event_id DESC LIMIT %s OFFSET %s", [*args, limit, offset]).fetchall()
        return rows, total
