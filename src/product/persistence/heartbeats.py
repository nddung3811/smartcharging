from __future__ import annotations

from datetime import UTC, datetime

from src.product.persistence.database import Database
from src.product.persistence.models import ServiceHeartbeatRow


def record_service_heartbeat(
    database: Database,
    *,
    service_id: str,
    service_kind: str,
    now: datetime | None = None,
) -> None:
    heartbeat_at = now or datetime.now(UTC)
    with database.transaction() as session:
        heartbeat = session.get(ServiceHeartbeatRow, service_id)
        if heartbeat is None:
            session.add(
                ServiceHeartbeatRow(
                    service_id=service_id,
                    service_kind=service_kind,
                    started_at=heartbeat_at,
                    last_heartbeat_at=heartbeat_at,
                )
            )
        else:
            heartbeat.service_kind = service_kind
            heartbeat.last_heartbeat_at = heartbeat_at
