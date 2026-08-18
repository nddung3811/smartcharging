import uuid
from datetime import datetime

from fastapi import APIRouter, Query, status

from src.api.deps import DatabaseSession, OperatorUser
from src.models.schemas.charger_telemetry import (
    ChargerTelemetryCreate,
    ChargerTelemetryResponse,
)
from src.models.schemas.grid import GridTelemetryCreate, GridTelemetryResponse
from src.services.telemetry import TelemetryService

router = APIRouter(prefix="/telemetry", tags=["Telemetry"])


@router.post(
    "/chargers",
    response_model=ChargerTelemetryResponse,
    status_code=status.HTTP_201_CREATED,
)
async def ingest_charger_telemetry(
    payload: ChargerTelemetryCreate,
    db: DatabaseSession,
    operator: OperatorUser,
) -> ChargerTelemetryResponse:
    telemetry = await TelemetryService(db).ingest_charger(payload)
    return ChargerTelemetryResponse.model_validate(telemetry)


@router.get(
    "/chargers/{charger_id}/latest", response_model=ChargerTelemetryResponse | None
)
async def latest_charger_telemetry(
    charger_id: uuid.UUID,
    db: DatabaseSession,
    operator: OperatorUser,
) -> ChargerTelemetryResponse | None:
    telemetry = await TelemetryService(db).latest_for_charger(charger_id)
    return ChargerTelemetryResponse.model_validate(telemetry) if telemetry else None


@router.get(
    "/chargers/{charger_id}/history",
    response_model=list[ChargerTelemetryResponse],
)
async def charger_telemetry_history(
    charger_id: uuid.UUID,
    db: DatabaseSession,
    operator: OperatorUser,
    start_time: datetime = Query(),
    end_time: datetime = Query(),
) -> list[ChargerTelemetryResponse]:
    records = await TelemetryService(db).charger_history(
        charger_id, start_time, end_time
    )
    return [ChargerTelemetryResponse.model_validate(item) for item in records]


@router.post(
    "/grid",
    response_model=GridTelemetryResponse,
    status_code=status.HTTP_201_CREATED,
)
async def ingest_grid_telemetry(
    payload: GridTelemetryCreate,
    db: DatabaseSession,
    operator: OperatorUser,
) -> GridTelemetryResponse:
    telemetry = await TelemetryService(db).ingest_grid(payload)
    return GridTelemetryResponse.model_validate(telemetry)


@router.get("/grid/latest", response_model=GridTelemetryResponse | None)
async def latest_grid_telemetry(
    db: DatabaseSession,
    operator: OperatorUser,
) -> GridTelemetryResponse | None:
    telemetry = await TelemetryService(db).latest_grid()
    return GridTelemetryResponse.model_validate(telemetry) if telemetry else None


@router.get("/grid/history", response_model=list[GridTelemetryResponse])
async def grid_telemetry_history(
    db: DatabaseSession,
    operator: OperatorUser,
    start_time: datetime = Query(),
    end_time: datetime = Query(),
) -> list[GridTelemetryResponse]:
    records = await TelemetryService(db).grid_history(start_time, end_time)
    return [GridTelemetryResponse.model_validate(item) for item in records]
