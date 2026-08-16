from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models.grid import GridConfig
from src.repositories.base import BaseRepository


class GridConfigRepository(BaseRepository[GridConfig]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(GridConfig, session)

    async def get_by_name(self, name: str) -> GridConfig | None:
        statement = select(GridConfig).where(GridConfig.name == name)
        return await self.session.scalar(statement)

    async def get_active(self) -> GridConfig | None:
        statement = (
            select(GridConfig)
            .where(GridConfig.is_active.is_(True))
            .order_by(GridConfig.updated_at.desc())
            .limit(1)
        )
        return await self.session.scalar(statement)

    async def list_active(self) -> list[GridConfig]:
        statement = (
            select(GridConfig)
            .where(GridConfig.is_active.is_(True))
            .order_by(GridConfig.name)
        )
        result = await self.session.scalars(statement)
        return list(result.all())
