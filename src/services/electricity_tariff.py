import uuid
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models.electricity_tariff import ElectricityTariff
from src.models.schemas.electricity_tariff import (
    ElectricityTariffCreate,
    ElectricityTariffUpdate,
)
from src.repositories.electricity_tariff import ElectricityTariffRepository
from src.services.base import BusinessRuleError, ResourceNotFoundError, transaction


class ElectricityTariffService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.tariffs = ElectricityTariffRepository(session)

    async def create(self, payload: ElectricityTariffCreate) -> ElectricityTariff:
        async with transaction(self.session):
            return await self.tariffs.create(payload.model_dump())

    async def list_effective_at(
        self, moment: datetime
    ) -> list[ElectricityTariff]:
        return await self.tariffs.list_effective_at(moment)

    async def update(
        self,
        tariff_id: uuid.UUID,
        payload: ElectricityTariffUpdate,
    ) -> ElectricityTariff:
        async with transaction(self.session):
            tariff = await self.tariffs.get_by_id(tariff_id)
            if tariff is None:
                raise ResourceNotFoundError("Electricity tariff not found")
            values = payload.model_dump(exclude_unset=True)
            start_time = values.get("start_time", tariff.start_time)
            end_time = values.get("end_time", tariff.end_time)
            effective_from = values.get("effective_from", tariff.effective_from)
            effective_to = values.get("effective_to", tariff.effective_to)
            if end_time <= start_time:
                raise BusinessRuleError("Invalid tariff time window")
            if effective_to and effective_to <= effective_from:
                raise BusinessRuleError("Invalid tariff effective window")
            return await self.tariffs.update(tariff, values)
