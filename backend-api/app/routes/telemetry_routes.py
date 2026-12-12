from datetime import datetime
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse
from app.models.utc_datetime import UtcDateTime


class TelemetryRoutes:
    """Expose read-only telemetry use cases through HTTP routes."""

    def __init__(self, service):
        self.service = service
        self.router = APIRouter(prefix="/api/v1")
        # Register bound methods so each router uses its own service instance.
        self.router.add_api_route("/health", self.health, methods=["GET"])
        self.router.add_api_route("/telemetry", self.history, methods=["GET"])
        self.router.add_api_route("/telemetry/latest", self.latest, methods=["GET"])
        self.router.add_api_route("/traces", self.traces, methods=["GET"])
        self.router.add_api_route("/cars/{car_id}/engine-temperature", self.car_engine_temperature, methods=["GET"])
        self.router.add_api_route("/cars/{car_id}/readings", self.car_readings, methods=["GET"])
        self.router.add_api_route("/cars/{car_id}/history", self.car_history, methods=["GET"])

    def car_history(
        self,
        car_id: Literal["CAR-01", "CAR-02"],
        run_id: str = Query(..., min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_-]+$"),
        sensor_field: Literal["speed", "throttle", "brake_pressure", "engine_temperature", "tyre_temperature", "battery_charge"] | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = Query(100, ge=1, le=1000),
        offset: int = Query(0, ge=0, le=100000),
    ):
        """Read saved history, oldest first, optionally filtered by sensor."""
        return self.service.car_history(run_id, car_id, sensor_field, start, end, limit, offset)

    def car_readings(
        self,
        car_id: Literal["CAR-01", "CAR-02"],
        run_id: str = Query(..., min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_-]+$"),
    ):
        """Return the latest saved value for each available car sensor."""
        result = self.service.latest_car_readings(run_id, car_id)
        if result is None:
            return JSONResponse(status_code=404, content={"error": {
                "code": "reading_not_found",
                "message": "No readings exist for this car and run.",
            }})
        return result

    def car_engine_temperature(
        self,
        car_id: Literal["CAR-01", "CAR-02"],
        run_id: str = Query(..., min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_-]+$"),
    ):
        """Read a saved engine temperature; this does not change the car."""
        reading = self.service.latest_car_engine_temperature(run_id, car_id)
        if reading is None:
            return JSONResponse(status_code=404, content={"error": {
                "code": "reading_not_found",
                "message": "No engine-temperature reading exists for this car and run.",
            }})
        return reading

    def health(self):
        """Check the API and its database."""
        return self.service.health()

    def history(
        self,
        start: datetime | None = None,
        end: datetime | None = None,
        device_id: str | None = None,
        metric: Literal["temperature", "pm25", "smoke", "leak"] | None = None,
        limit: int = Query(500, ge=1, le=1000),
        offset: int = Query(0, ge=0),
    ):
        """Read a time-ordered page of telemetry."""
        return self.service.history(
            UtcDateTime.parse(start),
            UtcDateTime.parse(end),
            device_id,
            metric,
            limit,
            offset,
        )

    def latest(
        self,
        device_id: str | None = None,
        metric: Literal["temperature", "pm25", "smoke", "leak"] | None = None,
    ):
        """Read the latest observation for each device and metric."""
        return self.service.latest(device_id, metric)

    def traces(
        self,
        page: int = Query(1, ge=1),
        page_size: int = Query(50, ge=1, le=100),
        trace_id: UUID | None = None,
        event_id: UUID | None = None,
        device_id: str | None = None,
        stage: (
            Literal[
                "mqtt_received",
                "message_validated",
                "message_rejected",
                "queue_enqueued",
                "queue_enqueue_failed",
                "transform_started",
                "transform_succeeded",
                "transform_failed",
                "database_write_started",
                "database_inserted",
                "database_duplicate",
                "database_write_failed",
            ]
            | None
        ) = None,
        outcome: (
            Literal["started", "succeeded", "rejected", "duplicate", "failed"] | None
        ) = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ):
        """Read filtered ingestion stages, newest first."""
        return self.service.traces(
            dict(
                trace_id=trace_id,
                event_id=event_id,
                device_id=device_id,
                stage=stage,
                outcome=outcome,
                start=UtcDateTime.parse(start),
                end=UtcDateTime.parse(end),
            ),
            page,
            page_size,
        )
