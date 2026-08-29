from datetime import timedelta

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.db.models.approval_request import ApprovalRequest, ApprovalStatus
from src.db.models.charging_request import ChargingRequest
from src.db.models.charging_schedule import ChargingSchedule, ChargingScheduleStatus
from src.db.models.charging_session import ChargingSession
from src.db.models.notification import NotificationType
from src.repositories.charging_session import ChargingSessionRepository
from src.schemas.notification import NotificationCreate
from src.services.base import utc_now
from src.services.notification import NotificationService
from src.services.notification_rendering import NotificationFactBundle


class ProactiveNotificationService:
    """Non-HITL resident events with persistent deduplication."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.sessions = ChargingSessionRepository(db)
        self.notifications = NotificationService(db)

    async def process(self) -> int:
        return (
            await self._notify_idle_fee_started()
            + await self._notify_upcoming_schedules()
            + await self._notify_expiring_holds()
            + await self._remind_pending_system_approvals()
        )

    async def _notify_idle_fee_started(self) -> int:
        now = utc_now()
        created = 0
        for charging_session in await self.sessions.list_full_occupied():
            if not (charging_session.pricing_snapshot or {}).get(
                "idle_fee_enabled", True
            ):
                continue
            if not charging_session.charging_completed_at:
                continue
            if now < charging_session.charging_completed_at + timedelta(minutes=10):
                continue
            notification = await self.notifications.create_once(
                NotificationCreate(
                    user_id=charging_session.vehicle.user_id,
                    notification_type=NotificationType.SYSTEM,
                    title="Đã bắt đầu tính phí giữ trụ",
                    content=(
                        "Xe đã đầy pin hơn 10 phút nhưng vẫn đang kết nối. "
                        "Vui lòng kết thúc phiên và rời trụ để tránh tăng phí."
                    ),
                    payload={
                        "event": "idle_fee_started",
                        "session_id": str(charging_session.id),
                    },
                ),
                event="idle_fee_started",
                entity_key="session_id",
                entity_id=str(charging_session.id),
            )
            created += int(notification is not None)
        return created

    async def _notify_upcoming_schedules(self) -> int:
        now = utc_now()
        window_end = now + timedelta(minutes=settings.schedule_reminder_minutes)
        result = await self.db.execute(
            select(ChargingSchedule, ChargingRequest.user_id)
            .join(ChargingRequest, ChargingRequest.id == ChargingSchedule.request_id)
            .where(
                ChargingSchedule.status == ChargingScheduleStatus.CONFIRMED,
                ChargingSchedule.arrival_due_at > now,
                ChargingSchedule.arrival_due_at <= window_end,
            )
        )
        created = 0
        for schedule, user_id in result.all():
            notification = await self.notifications.create_from_facts(
                user_id=user_id,
                bundle=NotificationFactBundle(
                    event="schedule_start_reminder",
                    entity_key="schedule_id",
                    entity_id=str(schedule.id),
                    notification_type=NotificationType.SCHEDULE_CHANGED,
                    title="Lịch sạc sắp bắt đầu",
                    fallback_content=(
                        f"Lịch sạc sẽ bắt đầu trong tối đa "
                        f"{settings.schedule_reminder_minutes} phút. "
                        "Hãy bảo đảm xe đã sẵn sàng tại đúng trạm."
                    ),
                    facts={
                        "remaining_minutes": settings.schedule_reminder_minutes,
                    },
                    evidence={
                        "schedule_id": str(schedule.id),
                        "station_id": str(schedule.station_id),
                    },
                ),
            )
            created += int(notification is not None)
        return created

    async def _notify_expiring_holds(self) -> int:
        now = utc_now()
        window_end = now + timedelta(
            minutes=settings.hold_expiring_reminder_minutes
        )
        result = await self.db.execute(
            select(ChargingSchedule, ChargingRequest.user_id)
            .join(ChargingRequest, ChargingRequest.id == ChargingSchedule.request_id)
            .where(
                ChargingSchedule.status == ChargingScheduleStatus.CONFIRMED,
                ChargingSchedule.hold_until > now,
                ChargingSchedule.hold_until <= window_end,
                ~exists(
                    select(ChargingSession.id).where(
                        ChargingSession.schedule_id == ChargingSchedule.id,
                        ChargingSession.plugged_at.is_not(None),
                    )
                ),
            )
        )
        created = 0
        for schedule, user_id in result.all():
            notification = await self.notifications.create_from_facts(
                user_id=user_id,
                bundle=NotificationFactBundle(
                    event="reservation_hold_expiring",
                    entity_key="schedule_id",
                    entity_id=str(schedule.id),
                    notification_type=NotificationType.SCHEDULE_CHANGED,
                    title="Thời gian giữ chỗ sắp hết",
                    fallback_content=(
                        f"Bạn còn khoảng {settings.hold_expiring_reminder_minutes} phút để check-in. "
                        f"Thời gian giữ chỗ kết thúc lúc {schedule.hold_until.isoformat()}."
                    ),
                    facts={
                        "hold_until": schedule.hold_until.isoformat(),
                        "remaining_minutes": settings.hold_expiring_reminder_minutes,
                    },
                    evidence={"schedule_id": str(schedule.id)},
                ),
            )
            created += int(notification is not None)
        return created

    async def _remind_pending_system_approvals(self) -> int:
        now = utc_now()
        approvals = list(
            (
                await self.db.scalars(
                    select(ApprovalRequest).where(
                        ApprovalRequest.status == ApprovalStatus.PENDING,
                        ApprovalRequest.trigger_source == "system",
                        ApprovalRequest.created_at
                        <= now
                        - timedelta(
                            minutes=settings.overload_approval_reminder_minutes
                        ),
                    )
                )
            ).all()
        )
        created = 0
        for approval in approvals:
            notification = await self.notifications.create_once(
                NotificationCreate(
                    user_id=approval.user_id,
                    notification_type=NotificationType.APPROVAL_REQUIRED,
                    title="Nhắc bạn về đề xuất điều phối tải",
                    content=(
                        "Đề xuất vẫn đang chờ trong chat. Agent chưa thực hiện bất kỳ "
                        "thay đổi nào khi chưa có quyết định của bạn."
                    ),
                    payload={
                        "event": "approval_reminder",
                        "approval_id": str(approval.id),
                        "conversation_id": (
                            str(approval.conversation_id)
                            if approval.conversation_id
                            else None
                        ),
                    },
                ),
                event="approval_reminder",
                entity_key="approval_id",
                entity_id=str(approval.id),
            )
            created += int(notification is not None)
        return created
