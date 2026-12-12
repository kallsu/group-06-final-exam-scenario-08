from datetime import datetime, timedelta, timezone
from app.entities.telemetry_repository_port import TelemetryRepositoryPort
from configurations.car_rules import evaluate_overtake, requires_engine_cooling, requires_tyre_warning

CAR_SENSOR_FIELDS = (
    "speed", "throttle", "brake_pressure", "engine_temperature",
    "tyre_temperature", "battery_charge",
)


class TelemetryService:
    """Coordinate read-only dashboard and trace use cases."""
    CAR_STALE_AFTER_SECONDS = 15

    def __init__(self, repository: TelemetryRepositoryPort, utcnow=None):
        self.repository = repository
        self.utcnow = utcnow or (lambda: datetime.now(timezone.utc))

    def health(self):
        """Confirm the data store is reachable."""
        self.repository.health()
        return {"status": "ok", "database": "ok", "checked_at": datetime.now(timezone.utc)}

    def history(self, start, end, device_id, metric, limit, offset):
        """Apply the default time window and return a history page."""
        end = end or datetime.now(timezone.utc)
        start = start or end - timedelta(minutes=5)
        if start >= end:
            raise ValueError("start must be earlier than end")
        rows, total = self.repository.history(dict(start=start, end=end, device_id=device_id, metric=metric), limit, offset)
        return dict(items=rows, total=total, limit=limit, offset=offset)

    def latest(self, device_id, metric):
        """Return current readings without inventing absent sensors."""
        return dict(items=self.repository.latest(dict(device_id=device_id, metric=metric)), checked_at=datetime.now(timezone.utc))

    def latest_car_engine_temperature(self, run_id, car_id):
        """Report the stored temperature and its cooling need without changing it."""
        reading = self.repository.latest_car_engine_temperature(run_id, car_id)
        if reading is None:
            return None
        return dict(reading, cooling_required=requires_engine_cooling(reading["engine_temperature"]))

    def car_history(self, run_id, car_id, sensor_field, start, end, limit, offset):
        """Use an explicit UTC window and return original, ordered history points."""
        if any(value is not None and value.utcoffset() is None for value in (start, end)):
            raise ValueError("History timestamps must include a timezone, for example Z or +07:00.")
        try:
            end = end.astimezone(timezone.utc) if end is not None else self.utcnow()
            start = start.astimezone(timezone.utc) if start is not None else end - timedelta(minutes=5)
        except (OverflowError, ValueError):
            raise ValueError("History timestamps are outside the supported date range.") from None
        if start >= end:
            raise ValueError("start must be earlier than end")
        rows, total = self.repository.car_history(run_id, car_id, sensor_field, start, end, limit, offset)
        return dict(car_id=car_id, run_id=run_id, sensor_field=sensor_field, start=start, end=end,
                    items=rows, total=total, limit=limit, offset=offset)

    def latest_car_readings(self, run_id, car_id):
        """Expose available readings and explicitly identify missing sensors."""
        rows = self.repository.latest_car_readings(run_id, car_id)
        if not rows:
            return None
        readings = {row["sensor_field"]: {key: value for key, value in row.items()
                                         if key != "sensor_field"} for row in rows}
        missing = [sensor for sensor in CAR_SENSOR_FIELDS if sensor not in readings]
        checked_at = self.utcnow()
        for reading in readings.values():
            observed_age = (checked_at - reading["observed_at"]).total_seconds()
            received_age = (checked_at - reading["received_at"]).total_seconds()
            reading["fresh"] = (0 <= observed_age < self.CAR_STALE_AFTER_SECONDS
                                and 0 <= received_age < self.CAR_STALE_AFTER_SECONDS)
            reading["age_seconds"] = observed_age
            reading["received_age_seconds"] = received_age
        stale = [sensor for sensor in CAR_SENSOR_FIELDS if sensor in readings and not readings[sensor]["fresh"]]
        return dict(car_id=car_id, run_id=run_id, readings=readings,
                    missing_readings=missing, complete=not missing,
                    checked_at=checked_at, freshness_threshold_seconds=self.CAR_STALE_AFTER_SECONDS,
                    data_fresh=not missing and not stale, stale_readings=stale,
                    last_observed_at=max(reading["observed_at"] for reading in readings.values()),
                    last_received_at=max(reading["received_at"] for reading in readings.values()),
                    cooling_required=(requires_engine_cooling(readings["engine_temperature"]["value"])
                                      if "engine_temperature" in readings else None),
                    tyre_warning=(requires_tyre_warning(readings["tyre_temperature"]["value"])
                                  if "tyre_temperature" in readings else None),
                    overtake=evaluate_overtake({sensor: reading["value"] for sensor, reading in readings.items()}))

    def traces(self, filters, page, page_size):
        """Return a trace page and its total page count."""
        if filters.get("start") and filters.get("end") and filters["start"] >= filters["end"]:
            raise ValueError("start must be earlier than end")
        rows, total = self.repository.traces(filters, page_size, (page - 1) * page_size)
        return dict(items=rows, page=page, page_size=page_size, total=total, total_pages=(total + page_size - 1) // page_size)
