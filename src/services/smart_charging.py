import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models.charging_schedule import ChargingSchedule
from src.db.models.notification import NotificationType
from src.db.models.user import User, UserRole
from src.models.schemas.audit_log import AuditLogCreate
from src.models.schemas.notification import NotificationCreate
from src.optimization.adapter import PostgreSQLOptimizationAdapter
from src.repositories.charging_request import ChargingRequestRepository
from src.services.audit_log import AuditLogService
from src.services.base import ResourceNotFoundError, transaction
from src.services.notification import NotificationService


class SmartChargingService:
    """Điều phối ownership và workflow optimize/persist lịch sạc."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.requests = ChargingRequestRepository(session)
        self.adapter = PostgreSQLOptimizationAdapter(session)

    async def optimize_request(
        self,
        request_id: uuid.UUID,
        actor: User,
        *,
        idempotency_key: str | None = None,
    ) -> ChargingSchedule:
        async with transaction(self.session):
            charging_request = await self.requests.get_by_id(request_id)
            if charging_request is None:
                raise ResourceNotFoundError("Charging request not found")
            if (
                actor.role == UserRole.RESIDENT
                and charging_request.user_id != actor.id
            ):
                raise ResourceNotFoundError("Charging request not found")
            persisted = await self.adapter.optimize_and_persist_with_status(
                request_id,
                idempotency_key=idempotency_key,
            )
            schedule = persisted.schedule
            if persisted.replayed:
                return schedule
            await AuditLogService(self.session).append(
                AuditLogCreate(
                    event_type="charging_request.optimized",
                    entity_type="charging_schedule",
                    entity_id=str(schedule.id),
                    actor_type=actor.role.value,
                    actor_id=actor.id,
                    request_id=str(request_id),
                    description="Charging schedule optimized",
                    new_value={"status": schedule.status.value, "version": schedule.version},
                    event_metadata={"idempotency_key": idempotency_key},
                )
            )
            await NotificationService(self.session).create(
                NotificationCreate(
                    user_id=charging_request.user_id,
                    notification_type=NotificationType.SCHEDULE_CREATED,
                    title="Lịch sạc đã được tạo",
                    content="Hệ thống đã tối ưu và tạo lịch sạc cho yêu cầu của bạn.",
                    payload={
                        "request_id": str(request_id),
                        "schedule_id": str(schedule.id),
                        "version": schedule.version,
                    },
                )
            )
            return schedule
