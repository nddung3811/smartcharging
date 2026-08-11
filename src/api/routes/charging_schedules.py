import uuid

from fastapi import APIRouter, status

from src.api.deps import DatabaseSession, OperatorUser
from src.models.schemas.charging_schedule import (
    ChargingScheduleCreate,
    ChargingScheduleResponse,
    ChargingScheduleStatusUpdate,
)
from src.models.schemas.charging_session import (
    ChargingSessionCreate,
    ChargingSessionResponse,
    ChargingSessionUpdate,
)
from src.db.models.charging_schedule import ChargingScheduleStatus
from src.db.models.charging_session import ChargingSessionStatus
from src.services.charging_session import ChargingSessionService
from src.services.charging_schedule import ChargingScheduleService

router = APIRouter(prefix="/charging-schedules", tags=["Charging Schedules"])


@router.get("", response_model=list[ChargingScheduleResponse])
async def list_schedule_queue(
    db: DatabaseSession,
    operator: OperatorUser,
) -> list[ChargingScheduleResponse]:
    schedules = await ChargingScheduleService(db).list_queue()
    return [ChargingScheduleResponse.model_validate(item) for item in schedules]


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


@router.post("/{schedule_id}/start-session", response_model=ChargingSessionResponse)
async def start_schedule_session(
    schedule_id: uuid.UUID,
    db: DatabaseSession,
    operator: OperatorUser,
) -> ChargingSessionResponse:
    schedule_service = ChargingScheduleService(db)
    schedule = await schedule_service.get(schedule_id)
    if schedule.status == ChargingScheduleStatus.PROPOSED:
        schedule = await schedule_service.transition(
            schedule_id, ChargingScheduleStatus.CONFIRMED
        )
    request = await schedule_service.requests.get_with_vehicle(schedule.request_id)
    if request is None:
        from src.services.base import ResourceNotFoundError
        raise ResourceNotFoundError("Charging request not found")
    session_service = ChargingSessionService(db)
    charging_session = await session_service.create(
        ChargingSessionCreate(
            request_id=request.id,
            schedule_id=schedule.id,
            charger_id=schedule.charger_id,
            vehicle_id=request.vehicle_id,
            start_soc=request.current_soc,
        )
    )
    charging_session = await session_service.update(
        charging_session.id,
        ChargingSessionUpdate(status=ChargingSessionStatus.CHARGING),
    )
    return ChargingSessionResponse.model_validate(charging_session)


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
