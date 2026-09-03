from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models.charger import Charger, ChargerStatus
from src.repositories.base import BaseRepository


class ChargerRepository(BaseRepository[Charger]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(Charger, session)

    async def get_by_code(self, code: str) -> Charger | None:
        statement = select(Charger).where(Charger.code == code.strip().upper())
        return await self.session.scalar(statement)

    async def get_for_update(self, charger_id) -> Charger | None:
        return await self.session.scalar(
            select(Charger).where(Charger.id == charger_id).with_for_update()
        )

    async def list_available(self) -> list[Charger]:
        statement = select(Charger).where(
            Charger.status == ChargerStatus.AVAILABLE,
            Charger.is_enabled.is_(True),
        ).order_by(Charger.code)
        result = await self.session.scalars(statement)
        return list(result.all())

    async def list_enabled(self) -> list[Charger]:
        statement = (
            select(Charger)
            .where(Charger.is_enabled.is_(True))
            .order_by(Charger.code)
        )
        result = await self.session.scalars(statement)
        return list(result.all())

    async def list_all(self) -> list[Charger]:
        result = await self.session.scalars(select(Charger).order_by(Charger.code))
        return list(result.all())

    async def update_operational_status(
        self,
        charger: Charger,
        *,
        status: ChargerStatus,
        current_power_kw: Decimal,
        last_seen_at: datetime | None = None,
    ) -> Charger:
        return await self.update(
            charger,
            {
                "status": status,
                "current_power_kw": current_power_kw,
                "last_seen_at": last_seen_at,
            },
        )
