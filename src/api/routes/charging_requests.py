import uuid

from fastapi import APIRouter, Header, Query, status

from src.api.deps import CurrentUser, DatabaseSession, OperatorUser
from src.models.schemas.charging_request import (
    ChargingRequestCreate,
    ChargingRequestResponse,
    ChargingRequestStatusUpdate,
    ChargingRequestUpdate,
)
from src.models.schemas.charging_schedule import ChargingScheduleResponse
from src.services.charging_request import ChargingRequestService
from src.services.smart_charging import SmartChargingService

router = APIRouter(prefix="/charging-requests", tags=["Charging Requests"])


@router.post(
    "", response_model=ChargingRequestResponse, status_code=status.HTTP_201_CREATED
)
async def create_request(
    payload: ChargingRequestCreate,
    db: DatabaseSession,
    current_user: CurrentUser,
    idempotency_key: str | None = Header(
        default=None,
        alias="Idempotency-Key",
        min_length=1,
        max_length=100,
    ),
) -> ChargingRequestResponse:
    request = await ChargingRequestService(db).create(
        current_user.id,
        payload,
        idempotency_key=idempotency_key,
    )
    return ChargingRequestResponse.model_validate(request)


@router.get("", response_model=list[ChargingRequestResponse])
async def list_requests(
    db: DatabaseSession,
    current_user: CurrentUser,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=100),
) -> list[ChargingRequestResponse]:
    requests = await ChargingRequestService(db).list_for_user(
        current_user.id, offset=offset, limit=limit
    )
    return [ChargingRequestResponse.model_validate(item) for item in requests]


@router.get("/{request_id}", response_model=ChargingRequestResponse)
async def get_request(
    request_id: uuid.UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
) -> ChargingRequestResponse:
    request = await ChargingRequestService(db).get_for_user(
        request_id, current_user.id
    )
    return ChargingRequestResponse.model_validate(request)


@router.patch("/{request_id}", response_model=ChargingRequestResponse)
async def update_request(
    request_id: uuid.UUID,
    payload: ChargingRequestUpdate,
    db: DatabaseSession,
    current_user: CurrentUser,
) -> ChargingRequestResponse:
    request = await ChargingRequestService(db).update(
        request_id, current_user.id, payload
    )
    return ChargingRequestResponse.model_validate(request)


@router.post("/{request_id}/cancel", response_model=ChargingRequestResponse)
async def cancel_request(
    request_id: uuid.UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
) -> ChargingRequestResponse:
    request = await ChargingRequestService(db).cancel(request_id, current_user.id)
    return ChargingRequestResponse.model_validate(request)


@router.patch("/{request_id}/status", response_model=ChargingRequestResponse)
async def update_request_status(
    request_id: uuid.UUID,
    payload: ChargingRequestStatusUpdate,
    db: DatabaseSession,
    operator: OperatorUser,
) -> ChargingRequestResponse:
    request = await ChargingRequestService(db).transition(request_id, payload.status)
    return ChargingRequestResponse.model_validate(request)


@router.post("/{request_id}/optimize", response_model=ChargingScheduleResponse)
async def optimize_request(
    request_id: uuid.UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
    idempotency_key: str | None = Header(
        default=None,
        alias="Idempotency-Key",
        min_length=1,
        max_length=100,
    ),
) -> ChargingScheduleResponse:
    schedule = await SmartChargingService(db).optimize_request(
        request_id,
        current_user,
        idempotency_key=idempotency_key,
    )
    return ChargingScheduleResponse.model_validate(schedule)
