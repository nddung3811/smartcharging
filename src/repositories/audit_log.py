import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models.audit_log import AuditLog
from src.repositories.base import BaseRepository


class AuditLogRepository(BaseRepository[AuditLog]):
    """Append và đọc audit log; không cung cấp update/delete chuyên biệt."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(AuditLog, session)

    async def list_recent(
        self, *, offset: int = 0, limit: int = 100
    ) -> list[AuditLog]:
        result = await self.session.scalars(
            select(AuditLog)
            .order_by(AuditLog.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(result.all())

    async def list_by_entity(
        self,
        entity_type: str,
        entity_id: str,
        *,
        offset: int = 0,
        limit: int = 100,
    ) -> list[AuditLog]:
        statement = (
            select(AuditLog)
            .where(
                AuditLog.entity_type == entity_type,
                AuditLog.entity_id == entity_id,
            )
            .order_by(AuditLog.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        result = await self.session.scalars(statement)
        return list(result.all())

    async def list_by_actor(
        self,
        actor_id: uuid.UUID,
        *,
        offset: int = 0,
        limit: int = 100,
    ) -> list[AuditLog]:
        statement = (
            select(AuditLog)
            .where(AuditLog.actor_id == actor_id)
            .order_by(AuditLog.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        result = await self.session.scalars(statement)
        return list(result.all())

    async def list_by_request_id(self, request_id: str) -> list[AuditLog]:
        statement = (
            select(AuditLog)
            .where(AuditLog.request_id == request_id)
            .order_by(AuditLog.created_at)
        )
        result = await self.session.scalars(statement)
        return list(result.all())
