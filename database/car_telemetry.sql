
BEGIN;

CREATE TABLE IF NOT EXISTS car_raw_events (
    event_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    car_id TEXT NOT NULL
        CHECK (car_id IN ('CAR-01', 'CAR-02')),
    observed_at TIMESTAMPTZ NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    mqtt_topic TEXT NOT NULL,
    raw_message TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS car_telemetry_events (
    event_id TEXT PRIMARY KEY
        REFERENCES car_raw_events(event_id),
    run_id TEXT NOT NULL,
    car_id TEXT NOT NULL
        CHECK (car_id IN ('CAR-01', 'CAR-02')),
    observed_at TIMESTAMPTZ NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT now(),

    sensor_field TEXT NOT NULL,
    numeric_value NUMERIC NOT NULL,
    unit TEXT NOT NULL,

    CHECK (
        (sensor_field = 'speed' AND unit = 'km/h')
        OR
        (sensor_field = 'throttle' AND unit = '%')
        OR
        (sensor_field = 'brake_pressure' AND unit = 'bar')
        OR
        (sensor_field = 'engine_temperature' AND unit = 'deg C')
        OR
        (sensor_field = 'tyre_temperature' AND unit = 'deg C')
        OR
        (sensor_field = 'battery_charge' AND unit = '%')
    ),

    CHECK (
        numeric_value NOT IN (
            'NaN'::NUMERIC,
            'Infinity'::NUMERIC,
            '-Infinity'::NUMERIC
        )
    )
);

-- Migrate existing event IDs without deleting stored data.
ALTER TABLE car_telemetry_events
    DROP CONSTRAINT IF EXISTS car_telemetry_events_event_id_fkey;

ALTER TABLE car_raw_events
    ALTER COLUMN event_id TYPE TEXT
    USING event_id::TEXT;

ALTER TABLE car_telemetry_events
    ALTER COLUMN event_id TYPE TEXT
    USING event_id::TEXT;

ALTER TABLE car_telemetry_events
    ADD CONSTRAINT car_telemetry_events_event_id_fkey
    FOREIGN KEY (event_id)
    REFERENCES car_raw_events(event_id);

CREATE INDEX IF NOT EXISTS ix_car_telemetry_history
    ON car_telemetry_events (
        run_id,
        car_id,
        sensor_field,
        observed_at DESC
    );

-- Support scenario event IDs in the existing trace table.
ALTER TABLE ingestion_trace_events
    ALTER COLUMN event_id TYPE TEXT
    USING event_id::TEXT;

COMMIT;
