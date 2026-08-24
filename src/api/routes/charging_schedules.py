import uuid

from fastapi import APIRouter

from src.api.deps import CurrentUser, DatabaseSession, OperatorUser
from src.models.schemas.charging_schedule import (
    ChargingScheduleConfirm,
    ChargingScheduleResponse,
)
from src.models.schemas.charging_session import ChargingSessionResponse
from src.repositories.charging_schedule import ChargingScheduleRepository
from src.services.charging_schedule import ChargingScheduleService
from src.services.smart_charging import SmartChargingService

router = APIRouter(prefix="/charging-schedules", tags=["Charging Schedules"])


@router.get("/mine", response_model=list[ChargingScheduleResponse])
async def list_my_schedules(
    db: DatabaseSession,
    current_user: CurrentUser,
) -> list[ChargingScheduleResponse]:
    await ChargingScheduleService(db).expire_proposals()
    schedules = await ChargingScheduleRepository(db).list_for_user(current_user.id)
    return [ChargingScheduleResponse.model_validate(item) for item in schedules]


@router.post("/{schedule_id}/confirm")
async def confirm_schedule(
    schedule_id: uuid.UUID,
    payload: ChargingScheduleConfirm,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    schedule, session = await SmartChargingService(db).confirm_schedule(
        schedule_id,
        current_user,
        station_id=payload.station_id,
    )
    return {
        "schedule": ChargingScheduleResponse.model_validate(schedule),
        "session": ChargingSessionResponse.model_validate(session),
    }


@router.get("", response_model=list[ChargingScheduleResponse])
async def list_schedule_queue(
    db: DatabaseSession,
    operator: OperatorUser,
) -> list[ChargingScheduleResponse]:
    schedules = await ChargingScheduleService(db).list_queue()
    return [ChargingScheduleResponse.model_validate(item) for item in schedules]


@router.get("/{schedule_id}", response_model=ChargingScheduleResponse)
async def get_schedule(
    schedule_id: uuid.UUID,
    db: DatabaseSession,
    operator: OperatorUser,
) -> ChargingScheduleResponse:
    schedule = await ChargingScheduleService(db).get(schedule_id)
    return ChargingScheduleResponse.model_validate(schedule)
