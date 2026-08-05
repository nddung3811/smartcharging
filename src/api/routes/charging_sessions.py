import uuid

from fastapi import APIRouter, status

from src.api.deps import DatabaseSession, OperatorUser
from src.models.schemas.charging_session import (
    ChargingSessionCreate,
    ChargingSessionResponse,
    ChargingSessionUpdate,
)
from src.services.charging_session import ChargingSessionService

router = APIRouter(prefix="/charging-sessions", tags=["Charging Sessions"])


@router.post(
    "", response_model=ChargingSessionResponse, status_code=status.HTTP_201_CREATED
)
async def create_session(
    payload: ChargingSessionCreate,
    db: DatabaseSession,
    operator: OperatorUser,
) -> ChargingSessionResponse:
    session = await ChargingSessionService(db).create(payload)
    return ChargingSessionResponse.model_validate(session)


@router.get("/active", response_model=list[ChargingSessionResponse])
async def list_active_sessions(
    db: DatabaseSession,
    operator: OperatorUser,
) -> list[ChargingSessionResponse]:
    sessions = await ChargingSessionService(db).list_active()
    return [ChargingSessionResponse.model_validate(item) for item in sessions]


@router.get("/{session_id}", response_model=ChargingSessionResponse)
async def get_session(
    session_id: uuid.UUID,
    db: DatabaseSession,
    operator: OperatorUser,
) -> ChargingSessionResponse:
    session = await ChargingSessionService(db).get(session_id)
    return ChargingSessionResponse.model_validate(session)


@router.patch("/{session_id}", response_model=ChargingSessionResponse)
async def update_session(
    session_id: uuid.UUID,
    payload: ChargingSessionUpdate,
    db: DatabaseSession,
    operator: OperatorUser,
) -> ChargingSessionResponse:
    session = await ChargingSessionService(db).update(session_id, payload)
    return ChargingSessionResponse.model_validate(session)
