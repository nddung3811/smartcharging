from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.db.models.approval_request import ApprovalStatus
from src.db.models.charging_session import ChargingSession
from src.db.models.notification import NotificationType
from src.models.schemas.notification import NotificationCreate
from src.repositories.approval_request import ApprovalRequestRepository
from src.repositories.charging_request import ChargingRequestRepository
from src.repositories.charging_session import ChargingSessionRepository
from src.repositories.telemetry import GridTelemetryRepository
from src.repositories.vehicle import VehicleRepository
from src.services.base import utc_now
from src.services.notification import NotificationService
from src.services.proactive_agent import ProactiveAgentService


@dataclass(frozen=True)
class ReductionCandidate:
    session: ChargingSession
    user_id: object
    proposed_power_kw: Decimal
    reduction_kw: Decimal
    score: Decimal
    deadline_slack_minutes: Decimal


class StationOverloadService:
    """Debounced, commitment-safe Tier-1 overload coordinator."""

    def __init__(self, db: AsyncSession, graph, llm) -> None:
        self.db = db
        self.sessions = ChargingSessionRepository(db)
        self.requests = ChargingRequestRepository(db)
        self.approvals = ApprovalRequestRepository(db)
        self.telemetry = GridTelemetryRepository(db)
        self.vehicles = VehicleRepository(db)
        self.proactive = ProactiveAgentService(db, graph, llm)

    async def process_station(self, station_id) -> int:
        recent = await self.telemetry.list_recent_for_station(
            station_id, limit=settings.overload_debounce_ticks
        )
        pending = await self.approvals.list_pending_system_overload_for_station(
            station_id
        )
        if not self._sustained_overload(recent):
            if pending and recent and (
                recent[0].total_load_kw / recent[0].power_limit_kw
                < Decimal(str(settings.overload_safe_ratio))
            ):
                await self._cancel_no_longer_needed(pending)
            return 0
        if pending:
            return 0

        latest = recent[0]
        safe_load_kw = latest.power_limit_kw * Decimal(
            str(settings.overload_safe_ratio)
        )
        required_reduction = max(Decimal("0"), latest.total_load_kw - safe_load_kw)
        if required_reduction <= 0:
            return 0

        candidates = await self._candidates(station_id)
        selected: list[ReductionCandidate] = []
        remaining = required_reduction
        for candidate in sorted(candidates, key=lambda item: item.score, reverse=True):
            selected.append(candidate)
            remaining -= candidate.reduction_kw
            if remaining <= 0:
                break
        # Partial safe reductions still improve the overload. Expose any
        # residual instead of suppressing every HITL request.
        if not selected:
            return 0

        created = 0
        ratio = latest.total_load_kw / latest.power_limit_kw
        for candidate in selected:
            reason = (
                f"Tải trạm đang ở {ratio * 100:.1f}%; hệ thống đề xuất giảm "
                "công suất để đưa tải về vùng an toàn"
            )
            await self.proactive.trigger_system_approval(
                user_id=candidate.user_id,
                event_type="station_overload",
                session_id=candidate.session.id,
                station_id=station_id,
                current_power_kw=candidate.session.current_power_kw,
                proposed_power_kw=candidate.proposed_power_kw,
                reason=reason,
                context={
                    "station_id": str(station_id),
                    "load_ratio": str(ratio),
                    "target_safe_ratio": str(settings.overload_safe_ratio),
                    "deadline_slack_minutes": str(
                        candidate.deadline_slack_minutes
                    ),
                    "residual_overload_kw": str(max(Decimal("0"), remaining)),
                },
            )
            created += 1
        return created

    async def _cancel_no_longer_needed(self, approvals) -> None:
        notification_service = NotificationService(self.db)
        for approval in approvals:
            await self.approvals.update(
                approval,
                {
                    "status": ApprovalStatus.CANCELLED,
                    "responded_at": utc_now(),
                    "response_note": "Tải trạm đã trở về vùng an toàn",
                },
            )
            await notification_service.create_once(
                NotificationCreate(
                    user_id=approval.user_id,
                    notification_type=NotificationType.SYSTEM,
                    title="Không còn cần giảm công suất",
                    content=(
                        "Tải trạm đã trở về vùng an toàn trước khi bạn phản hồi; "
                        "đề xuất điều chỉnh đã tự hủy."
                    ),
                    payload={
                        "event": "overload_approval_cancelled",
                        "approval_id": str(approval.id),
                        "conversation_id": (
                            str(approval.conversation_id)
                            if approval.conversation_id
                            else None
                        ),
                    },
                ),
                event="overload_approval_cancelled",
                entity_key="approval_id",
                entity_id=str(approval.id),
            )

    def _sustained_overload(self, recent) -> bool:
        if len(recent) < settings.overload_debounce_ticks:
            return False
        cutoff = utc_now() - timedelta(
            seconds=settings.overload_telemetry_max_age_seconds
        )
        threshold = Decimal(str(settings.overload_trigger_ratio))
        return all(
            item.measured_at >= cutoff
            and item.total_load_kw / item.power_limit_kw >= threshold
            for item in recent
        )

    async def _candidates(self, station_id) -> list[ReductionCandidate]:
        now = utc_now()
        candidates = []
        minimum = Decimal(str(settings.overload_min_power_kw))
        for charging_session in await self.sessions.list_charging_for_station(
            station_id
        ):
            if charging_session.current_power_kw <= minimum:
                continue
            if await self.approvals.has_pending_reduce_power_for_session(
                charging_session.id
            ):
                continue
            request = (
                await self.requests.get_by_id(charging_session.request_id)
                if charging_session.request_id
                else None
            )
            if request is None or request.departure_time <= now:
                continue
            vehicle = await self.vehicles.get_by_id(charging_session.vehicle_id)
            if vehicle is None:
                continue
            current_soc = charging_session.current_soc or Decimal("0")
            remaining_battery = max(
                Decimal("0"),
                vehicle.battery_capacity_kwh
                * (request.target_soc - current_soc)
                / Decimal("100"),
            )
            proposed = max(
                minimum,
                (charging_session.current_power_kw * Decimal("0.7")).quantize(
                    Decimal("0.01")
                ),
            )
            hours_needed = remaining_battery / (
                proposed * vehicle.charging_efficiency
            )
            available_hours = Decimal(
                str((request.departure_time - now).total_seconds() / 3600)
            )
            if hours_needed > available_hours:
                continue
            slack_minutes = (available_hours - hours_needed) * Decimal("60")
            progress = min(
                Decimal("1"),
                current_soc / max(request.target_soc, Decimal("1")),
            )
            priority_inverse = Decimal("1") / Decimal(request.priority + 1)
            recent = await self.approvals.latest_reduction_for_session(
                charging_session.id
            )
            recent_penalty = Decimal("0")
            if recent and recent.executed_at and recent.executed_at >= now - timedelta(hours=1):
                recent_penalty = Decimal("1000")
            score = (
                slack_minutes * Decimal("10")
                + (Decimal("1") - progress) * Decimal("20")
                + priority_inverse * Decimal("5")
                - recent_penalty
            )
            candidates.append(
                ReductionCandidate(
                    session=charging_session,
                    user_id=vehicle.user_id,
                    proposed_power_kw=proposed,
                    reduction_kw=charging_session.current_power_kw - proposed,
                    score=score,
                    deadline_slack_minutes=slack_minutes,
                )
            )
        return candidates
