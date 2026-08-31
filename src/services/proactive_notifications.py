import math
from datetime import datetime, timedelta

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.timezone import ensure_app_timezone
from src.db.models.approval_request import ApprovalRequest, ApprovalStatus
from src.db.models.charging_request import ChargingRequest
from src.db.models.charging_schedule import ChargingSchedule, ChargingScheduleStatus
from src.db.models.charging_session import ChargingSession, ChargingSessionStatus
from src.db.models.notification import NotificationType
from src.db.models.vehicle import Vehicle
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
            + await self._notify_full_charge_soon()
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
            remaining_minutes = max(
                1,
                math.ceil((schedule.arrival_due_at - now).total_seconds() / 60),
            )
            travel_minutes = (
                float(schedule.route_duration_minutes)
                if schedule.route_duration_minutes is not None
                else None
            )
            notification = await self.notifications.create_from_facts(
                user_id=user_id,
                bundle=NotificationFactBundle(
                    event="schedule_start_reminder",
                    entity_key="schedule_id",
                    entity_id=str(schedule.id),
                    notification_type=NotificationType.SCHEDULE_CHANGED,
                    title="Lịch sạc sắp bắt đầu",
                    fallback_content=(
                        f"Bạn còn khoảng {remaining_minutes} phút để đến trạm. "
                        f"Hệ thống sẽ giữ chỗ đến {_format_vietnam_datetime(schedule.hold_until)}; "
                        "hãy check-in trước mốc này."
                    ),
                    facts={
                        "remaining_minutes": remaining_minutes,
                        "travel_minutes": travel_minutes,
                        "arrival_due_at": schedule.arrival_due_at.isoformat(),
                        "hold_until": schedule.hold_until.isoformat(),
                    },
                    evidence={
                        "schedule_id": str(schedule.id),
                        "station_id": str(schedule.station_id),
                    },
                ),
            )
            created += int(notification is not None)
        return created

    async def _notify_full_charge_soon(self) -> int:
        """Warn once when a charging session is estimated to reach 100% soon."""

        now = utc_now()
        result = await self.db.execute(
            select(
                ChargingSession,
                Vehicle.user_id,
                Vehicle.battery_capacity_kwh,
                Vehicle.charging_efficiency,
            )
            .join(Vehicle, Vehicle.id == ChargingSession.vehicle_id)
            .where(
                ChargingSession.status == ChargingSessionStatus.CHARGING,
                ChargingSession.current_soc.is_not(None),
                ChargingSession.current_soc < 100,
                ChargingSession.current_power_kw > 0,
            )
        )
        created = 0
        for charging_session, user_id, capacity_kwh, efficiency in result.all():
            remaining_grid_kwh = (
                capacity_kwh
                * (100 - charging_session.current_soc)
                / 100
                / efficiency
            )
            remaining_minutes = max(
                1,
                math.ceil(
                    float(
                        remaining_grid_kwh
                        / charging_session.current_power_kw
                        * 60
                    )
                ),
            )
            if remaining_minutes > settings.full_charge_reminder_minutes:
                continue
            estimated_full_at = now + timedelta(minutes=remaining_minutes)
            notification = await self.notifications.create_from_facts(
                user_id=user_id,
                bundle=NotificationFactBundle(
                    event="battery_full_soon",
                    entity_key="session_id",
                    entity_id=str(charging_session.id),
                    notification_type=NotificationType.CHARGING_COMPLETED,
                    title="Xe sắp sạc đầy",
                    fallback_content=(
                        f"Xe dự kiến đầy 100% sau khoảng {remaining_minutes} phút, "
                        f"vào lúc {_format_vietnam_datetime(estimated_full_at)}."
                    ),
                    facts={
                        "remaining_minutes": remaining_minutes,
                        "estimated_full_at": estimated_full_at.isoformat(),
                    },
                    evidence={"session_id": str(charging_session.id)},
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
                        "Thời gian giữ chỗ kết thúc lúc "
                        f"{_format_vietnam_datetime(schedule.hold_until)}."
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


def _format_vietnam_datetime(value: datetime) -> str:
    return ensure_app_timezone(value).strftime("%H:%M ngày %d/%m/%Y")
