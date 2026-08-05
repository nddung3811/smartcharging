import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models.grid import GridConfig
from src.models.schemas.grid import GridConfigCreate, GridConfigUpdate
from src.repositories.grid import GridConfigRepository
from src.services.base import (
    BusinessRuleError,
    ConflictError,
    ResourceNotFoundError,
    transaction,
)


class GridConfigService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.configs = GridConfigRepository(session)

    async def create(self, payload: GridConfigCreate) -> GridConfig:
        if payload.reserved_power_kw >= payload.site_power_limit_kw:
            raise BusinessRuleError("Reserved power must be below site power limit")
        async with transaction(self.session):
            if await self.configs.get_by_name(payload.name):
                raise ConflictError("Grid configuration name already exists")
            return await self.configs.create(payload.model_dump())

    async def get_active(self) -> GridConfig:
        config = await self.configs.get_active()
        if config is None:
            raise ResourceNotFoundError("Active grid configuration not found")
        return config

    async def update(
        self,
        config_id: uuid.UUID,
        payload: GridConfigUpdate,
    ) -> GridConfig:
        async with transaction(self.session):
            config = await self.configs.get_by_id(config_id)
            if config is None:
                raise ResourceNotFoundError("Grid configuration not found")
            values = payload.model_dump(exclude_unset=True)
            limit = values.get("site_power_limit_kw", config.site_power_limit_kw)
            reserved = values.get("reserved_power_kw", config.reserved_power_kw)
            if reserved >= limit:
                raise BusinessRuleError("Reserved power must be below site power limit")
            return await self.configs.update(config, values)
