import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models.optimization_run import OptimizationRun
from src.repositories.base import BaseRepository


class OptimizationRunRepository(BaseRepository[OptimizationRun]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(OptimizationRun, session)

    async def list_for_operator(
        self,
        *,
        request_id: uuid.UUID | None = None,
        status: str | None = None,
        limit: int = 50,
    ) -> list[OptimizationRun]:
        statement = select(OptimizationRun)
        if request_id is not None:
            statement = statement.where(OptimizationRun.request_id == request_id)
        if status is not None:
            statement = statement.where(OptimizationRun.status == status)
        result = await self.session.scalars(
            statement.order_by(OptimizationRun.created_at.desc(), OptimizationRun.id.desc()).limit(limit)
        )
        return list(result.all())
