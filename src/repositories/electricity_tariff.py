from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models.electricity_tariff import ElectricityTariff
from src.repositories.base import BaseRepository


class ElectricityTariffRepository(BaseRepository[ElectricityTariff]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(ElectricityTariff, session)

    async def list_effective_at(self, moment: datetime) -> list[ElectricityTariff]:
        statement = (
            select(ElectricityTariff)
            .where(
                ElectricityTariff.is_active.is_(True),
                ElectricityTariff.day_of_week == moment.weekday(),
                ElectricityTariff.start_time <= moment.time(),
                ElectricityTariff.end_time > moment.time(),
                ElectricityTariff.effective_from <= moment,
                or_(
                    ElectricityTariff.effective_to.is_(None),
                    ElectricityTariff.effective_to > moment,
                ),
            )
            .order_by(ElectricityTariff.price_per_kwh)
        )
        result = await self.session.scalars(statement)
        return list(result.all())

    async def list_active(self) -> list[ElectricityTariff]:
        statement = (
            select(ElectricityTariff)
            .where(ElectricityTariff.is_active.is_(True))
            .order_by(
                ElectricityTariff.day_of_week,
                ElectricityTariff.start_time,
            )
        )
        result = await self.session.scalars(statement)
        return list(result.all())
