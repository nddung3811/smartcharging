import uuid

from fastapi import APIRouter, status

from src.api.deps import DatabaseSession, OperatorUser
from src.models.schemas.charging_schedule import (
    ChargingScheduleCreate,
    ChargingScheduleResponse,
    ChargingScheduleStatusUpdate,
)
from src.services.charging_schedule import ChargingScheduleService

router = APIRouter(prefix="/charging-schedules", tags=["Charging Schedules"])


@router.post(
    "", response_model=ChargingScheduleResponse, status_code=status.HTTP_201_CREATED
)
async def create_schedule(
    payload: ChargingScheduleCreate,
    db: DatabaseSession,
    operator: OperatorUser,
) -> ChargingScheduleResponse:
    schedule = await ChargingScheduleService(db).create(payload)
    return ChargingScheduleResponse.model_validate(schedule)


@router.get("/{schedule_id}", response_model=ChargingScheduleResponse)
async def get_schedule(
    schedule_id: uuid.UUID,
    db: DatabaseSession,
    operator: OperatorUser,
) -> ChargingScheduleResponse:
    schedule = await ChargingScheduleService(db).get(schedule_id)
    return ChargingScheduleResponse.model_validate(schedule)


@router.patch("/{schedule_id}/status", response_model=ChargingScheduleResponse)
async def update_schedule_status(
    schedule_id: uuid.UUID,
    payload: ChargingScheduleStatusUpdate,
    db: DatabaseSession,
    operator: OperatorUser,
) -> ChargingScheduleResponse:
    schedule = await ChargingScheduleService(db).transition(
        schedule_id, payload.status
    )
    return ChargingScheduleResponse.model_validate(schedule)
