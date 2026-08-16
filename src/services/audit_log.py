from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models.audit_log import AuditLog
from src.models.schemas.audit_log import AuditLogCreate
from src.repositories.audit_log import AuditLogRepository
from src.services.base import transaction


class AuditLogService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.audit_logs = AuditLogRepository(session)

    async def append(self, payload: AuditLogCreate) -> AuditLog:
        async with transaction(self.session):
            return await self.audit_logs.create(payload.model_dump())

    async def list_by_entity(
        self,
        entity_type: str,
        entity_id: str,
        *,
        offset: int = 0,
        limit: int = 100,
    ) -> list[AuditLog]:
        return await self.audit_logs.list_by_entity(
            entity_type,
            entity_id,
            offset=offset,
            limit=limit,
        )

    async def list_recent(
        self, *, offset: int = 0, limit: int = 100
    ) -> list[AuditLog]:
        return await self.audit_logs.list_recent(offset=offset, limit=limit)
