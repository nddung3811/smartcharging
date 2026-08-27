import uuid
from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.db.models.charging_request import ChargingRequestStatus
from src.db.models.charging_schedule import ChargingSchedule, ChargingScheduleStatus
from src.db.models.notification import NotificationType
from src.db.models.user import User, UserRole
from src.models.schemas.audit_log import AuditLogCreate
from src.models.schemas.notification import NotificationCreate
from src.optimization.adapter import PostgreSQLOptimizationAdapter
from src.repositories.charging_request import ChargingRequestRepository
from src.repositories.charging_schedule import ChargingScheduleRepository
from src.repositories.charging_session import ChargingSessionRepository
from src.services.audit_log import AuditLogService
from src.services.base import (
    BusinessRuleError,
    InvalidStateError,
    ResourceNotFoundError,
    transaction,
    utc_now,
)
from src.services.notification import NotificationService


class SmartChargingService:
    """Điều phối ownership và workflow optimize/persist lịch sạc."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.requests = ChargingRequestRepository(session)
        self.schedules = ChargingScheduleRepository(session)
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
                raise ResourceNotFoundError(
                    "Charging request not found",
                    detail_code="charging_request_not_found",
                )
            if (
                actor.role == UserRole.RESIDENT
                and charging_request.user_id != actor.id
            ):
                raise ResourceNotFoundError(
                    "Charging request not found",
                    detail_code="charging_request_not_found",
                )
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

    async def confirm_schedule(
        self,
        schedule_id: uuid.UUID,
        actor: User,
        *,
        station_id: uuid.UUID | None = None,
    ):
        """Confirm the resident's station choice and create its simulator session."""

        async with transaction(self.session):
            proposal = await self.schedules.get_with_slots(schedule_id)
            if proposal is None:
                raise ResourceNotFoundError("Charging schedule not found")
            request = await self.requests.get_by_id(proposal.request_id)
            if request is None or (
                actor.role == UserRole.RESIDENT and request.user_id != actor.id
            ):
                raise ResourceNotFoundError("Charging schedule not found")

            if (
                proposal.status == ChargingScheduleStatus.PROPOSED
                and proposal.created_at
                + timedelta(seconds=settings.proposal_ttl_seconds)
                <= utc_now()
            ):
                await self.schedules.update_status(
                    proposal, ChargingScheduleStatus.CANCELLED
                )
                await self.requests.update_status(
                    request, ChargingRequestStatus.CANCELLED,
                )
                # The API dependency already opened a transaction while
                # authenticating the resident. Persist this release before
                # raising the expected 409; otherwise its rollback would keep
                # the vehicle locked by the stale AWS proposal.
                await self.session.commit()
                raise InvalidStateError(
                    "Đề xuất đã quá 3 phút và được hủy tự động. "
                    "Bạn có thể tạo một lịch sạc mới."
                )

            selected_station_id = station_id or proposal.station_id
            recommended_ids = {
                uuid.UUID(str(item["station_id"]))
                for item in (proposal.optimization_reason or {}).get(
                    "station_recommendations", []
                )
            }
            recommended_ids.add(proposal.station_id)
            if selected_station_id not in recommended_ids:
                raise BusinessRuleError("Station is not in the recommended options")
            confirmation_key = f"confirm-{proposal.id}-{selected_station_id}"
            replay = await self.schedules.get_by_idempotency_key(
                request.id, confirmation_key, with_slots=True
            )
            if proposal.status not in {
                ChargingScheduleStatus.PROPOSED,
                ChargingScheduleStatus.CONFIRMED,
            }:
                replayed_session = (
                    await ChargingSessionRepository(self.session).get_active_by_schedule(
                        replay.id
                    )
                    if replay is not None
                    else None
                )
                if replay is not None and replayed_session is not None:
                    return replay, replayed_session
                raise InvalidStateError("Charging schedule can no longer be confirmed")
            # Re-optimize at confirmation time so a stale proposal cannot claim
            # a connector that another resident has already confirmed.
            persisted = await self.adapter.optimize_and_persist_with_status(
                request.id,
                idempotency_key=confirmation_key,
                station_id=selected_station_id,
            )
            selected = persisted.schedule
            if selected.status == ChargingScheduleStatus.PROPOSED:
                selected = await self.schedules.update_status(
                    selected, ChargingScheduleStatus.CONFIRMED
                )

            from src.services.charging_session import ChargingSessionService

            session_service = ChargingSessionService(self.session)
            charging_session = await session_service.sessions.get_active_by_schedule(
                selected.id
            )
            if charging_session is None:
                charging_session = await session_service.create_from_schedule(
                    selected.id, actor
                )
            # Status transitions expire ORM attributes. Reload the relationship
            # explicitly so FastAPI/Pydantic never triggers async lazy loading
            # while serializing the response.
            loaded_selected = await self.schedules.get_with_slots(selected.id)
            if loaded_selected is None:
                raise ResourceNotFoundError("Charging schedule not found")
            return loaded_selected, charging_session
