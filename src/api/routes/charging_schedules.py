import uuid

from fastapi import APIRouter

from src.api.deps import CurrentUser, DatabaseSession, OperatorUser
from src.repositories.charging_schedule import ChargingScheduleRepository
from src.schemas.charging_schedule import (
    ChargingScheduleResponse,
    HoldExtensionAcceptance,
    HoldExtensionQuote,
    HoldExtensionRequest,
)
from src.services.charging_schedule import ChargingScheduleService

router = APIRouter(prefix="/charging-schedules", tags=["Charging Schedules"])


@router.get("/mine", response_model=list[ChargingScheduleResponse])
async def list_my_schedules(
    db: DatabaseSession,
    current_user: CurrentUser,
) -> list[ChargingScheduleResponse]:
    await ChargingScheduleService(db).expire_proposals()
    schedules = await ChargingScheduleRepository(db).list_for_user(current_user.id)
    return [ChargingScheduleResponse.model_validate(item) for item in schedules]


@router.post("/{schedule_id}/hold-extension/quote", response_model=HoldExtensionQuote)
async def quote_hold_extension(
    schedule_id: uuid.UUID,
    payload: HoldExtensionRequest,
    db: DatabaseSession,
    current_user: CurrentUser,
) -> HoldExtensionQuote:
    return await ChargingScheduleService(db).quote_hold_extension(
        schedule_id, current_user.id, payload.minutes
    )


@router.post("/{schedule_id}/hold-extension", response_model=ChargingScheduleResponse)
async def extend_hold(
    schedule_id: uuid.UUID,
    payload: HoldExtensionAcceptance,
    db: DatabaseSession,
    current_user: CurrentUser,
) -> ChargingScheduleResponse:
    schedule = await ChargingScheduleService(db).extend_hold(
        schedule_id, current_user.id, payload
    )
    return ChargingScheduleResponse.model_validate(schedule)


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
