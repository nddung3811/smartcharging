import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models.charger import Charger
from src.models.schemas.charger import (
    ChargerCreate,
    ChargerStatusUpdate,
    ChargerUpdate,
)
from src.repositories.charger import ChargerRepository
from src.services.base import (
    BusinessRuleError,
    ConflictError,
    ResourceNotFoundError,
    transaction,
)


class ChargerService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.chargers = ChargerRepository(session)

    async def create(self, payload: ChargerCreate) -> Charger:
        async with transaction(self.session):
            if await self.chargers.get_by_code(payload.code):
                raise ConflictError("Charger code already exists")
            return await self.chargers.create(payload.model_dump())

    async def get(self, charger_id: uuid.UUID) -> Charger:
        charger = await self.chargers.get_by_id(charger_id)
        if charger is None:
            raise ResourceNotFoundError("Charger not found")
        return charger

    async def list_available(self) -> list[Charger]:
        return await self.chargers.list_available()

    async def update(self, charger_id: uuid.UUID, payload: ChargerUpdate) -> Charger:
        async with transaction(self.session):
            charger = await self.chargers.get_by_id(charger_id)
            if charger is None:
                raise ResourceNotFoundError("Charger not found")
            values = payload.model_dump(exclude_unset=True)
            new_limit = values.get("max_power_kw", charger.max_power_kw)
            if charger.current_power_kw > new_limit:
                raise BusinessRuleError("max_power_kw is below current charger power")
            return await self.chargers.update(charger, values)

    async def update_status(
        self,
        charger_id: uuid.UUID,
        payload: ChargerStatusUpdate,
    ) -> Charger:
        async with transaction(self.session):
            charger = await self.chargers.get_by_id(charger_id)
            if charger is None:
                raise ResourceNotFoundError("Charger not found")
            if payload.current_power_kw > charger.max_power_kw:
                raise BusinessRuleError("Current power exceeds charger limit")
            return await self.chargers.update_operational_status(
                charger,
                status=payload.status,
                current_power_kw=payload.current_power_kw,
                last_seen_at=payload.last_seen_at,
            )
