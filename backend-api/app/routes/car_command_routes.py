"""Authenticated command submission and scoped command-status reads."""
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Body, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse


class CarCommandRoutes:
    def __init__(self, service):
        self.service = service
        self.router = APIRouter(prefix="/api/v1/cars")
        self.router.add_api_route("/{car_id}/commands", self.command, methods=["POST"], status_code=202)
        self.router.add_api_route("/{car_id}/commands/{command_id}", self.status, methods=["GET"])

    def command(self, request: Request, car_id: Literal["CAR-01", "CAR-02"], payload: object = Body(...)):
        self.service.authorize(request.headers.getlist("authorization"), write=True)
        result = self.service.command(car_id, payload)
        return JSONResponse(status_code=202, content=jsonable_encoder(result),
                            headers={"Cache-Control": "no-store"})

    def status(self, request: Request, car_id: Literal["CAR-01", "CAR-02"], command_id: UUID,
               run_id: str = Query(..., min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")):
        self.service.authorize(request.headers.getlist("authorization"))
        result = self.service.status(car_id, run_id, str(command_id))
        return JSONResponse(content=jsonable_encoder(result), headers={"Cache-Control": "no-store"})
