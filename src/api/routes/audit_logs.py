from fastapi import APIRouter, Query

from src.api.deps import AdminUser, DatabaseSession
from src.models.schemas.audit_log import AuditLogResponse
from src.services.audit_log import AuditLogService

router = APIRouter(prefix="/audit-logs", tags=["Audit Logs"])


@router.get("", response_model=list[AuditLogResponse])
async def list_audit_logs(
    db: DatabaseSession,
    admin: AdminUser,
    entity_type: str | None = None,
    entity_id: str | None = None,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=100),
) -> list[AuditLogResponse]:
    service = AuditLogService(db)
    if entity_type is not None and entity_id is not None:
        logs = await service.list_by_entity(
            entity_type, entity_id, offset=offset, limit=limit
        )
    else:
        logs = await service.list_recent(offset=offset, limit=limit)
    return [AuditLogResponse.model_validate(item) for item in logs]
