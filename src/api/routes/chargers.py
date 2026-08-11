import uuid

from fastapi import APIRouter, status

from src.api.deps import CurrentUser, DatabaseSession, OperatorUser
from src.models.schemas.charger import (
    ChargerCreate,
    ChargerResponse,
    ChargerStatusUpdate,
    ChargerUpdate,
)
from src.services.charger import ChargerService

router = APIRouter(prefix="/chargers", tags=["Chargers"])


@router.get("/all", response_model=list[ChargerResponse])
async def list_all_chargers(
    db: DatabaseSession,
    operator: OperatorUser,
) -> list[ChargerResponse]:
    chargers = await ChargerService(db).chargers.list_all()
    return [ChargerResponse.model_validate(item) for item in chargers]


@router.get("", response_model=list[ChargerResponse])
async def list_available_chargers(
    db: DatabaseSession,
    current_user: CurrentUser,
) -> list[ChargerResponse]:
    chargers = await ChargerService(db).list_available()
    return [ChargerResponse.model_validate(item) for item in chargers]


@router.get("/{charger_id}", response_model=ChargerResponse)
async def get_charger(
    charger_id: uuid.UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
) -> ChargerResponse:
    return ChargerResponse.model_validate(await ChargerService(db).get(charger_id))


@router.post("", response_model=ChargerResponse, status_code=status.HTTP_201_CREATED)
async def create_charger(
    payload: ChargerCreate,
    db: DatabaseSession,
    operator: OperatorUser,
) -> ChargerResponse:
    return ChargerResponse.model_validate(await ChargerService(db).create(payload))


@router.patch("/{charger_id}", response_model=ChargerResponse)
async def update_charger(
    charger_id: uuid.UUID,
    payload: ChargerUpdate,
    db: DatabaseSession,
    operator: OperatorUser,
) -> ChargerResponse:
    return ChargerResponse.model_validate(
        await ChargerService(db).update(charger_id, payload)
    )


@router.patch("/{charger_id}/status", response_model=ChargerResponse)
async def update_charger_status(
    charger_id: uuid.UUID,
    payload: ChargerStatusUpdate,
    db: DatabaseSession,
    operator: OperatorUser,
) -> ChargerResponse:
    return ChargerResponse.model_validate(
        await ChargerService(db).update_status(charger_id, payload)
    )
