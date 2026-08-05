from fastapi import APIRouter, Query

from src.api.deps import AdminUser, DatabaseSession
from src.models.schemas.audit_log import AuditLogResponse
from src.services.audit_log import AuditLogService

router = APIRouter(prefix="/audit-logs", tags=["Audit Logs"])


@router.get("", response_model=list[AuditLogResponse])
async def list_audit_logs(
    entity_type: str,
    entity_id: str,
    db: DatabaseSession,
    admin: AdminUser,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=100),
) -> list[AuditLogResponse]:
    logs = await AuditLogService(db).list_by_entity(
        entity_type, entity_id, offset=offset, limit=limit
    )
    return [AuditLogResponse.model_validate(item) for item in logs]
