import uuid
from datetime import datetime

from fastapi import APIRouter, Query, status

from src.api.deps import DatabaseSession, OperatorUser
from src.models.schemas.electricity_tariff import (
    ElectricityTariffCreate,
    ElectricityTariffResponse,
    ElectricityTariffUpdate,
)
from src.services.electricity_tariff import ElectricityTariffService

router = APIRouter(prefix="/tariffs", tags=["Electricity Tariffs"])


@router.get("/effective", response_model=list[ElectricityTariffResponse])
async def list_effective_tariffs(
    db: DatabaseSession,
    operator: OperatorUser,
    moment: datetime = Query(),
) -> list[ElectricityTariffResponse]:
    tariffs = await ElectricityTariffService(db).list_effective_at(moment)
    return [ElectricityTariffResponse.model_validate(item) for item in tariffs]


@router.post(
    "", response_model=ElectricityTariffResponse, status_code=status.HTTP_201_CREATED
)
async def create_tariff(
    payload: ElectricityTariffCreate,
    db: DatabaseSession,
    operator: OperatorUser,
) -> ElectricityTariffResponse:
    tariff = await ElectricityTariffService(db).create(payload)
    return ElectricityTariffResponse.model_validate(tariff)


@router.patch("/{tariff_id}", response_model=ElectricityTariffResponse)
async def update_tariff(
    tariff_id: uuid.UUID,
    payload: ElectricityTariffUpdate,
    db: DatabaseSession,
    operator: OperatorUser,
) -> ElectricityTariffResponse:
    tariff = await ElectricityTariffService(db).update(tariff_id, payload)
    return ElectricityTariffResponse.model_validate(tariff)
