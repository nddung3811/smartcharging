import uuid
from datetime import datetime
from decimal import Decimal, InvalidOperation

from pydantic import TypeAdapter, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.db.models.approval_request import (
    ApprovalActionType,
    ApprovalRequest,
    ApprovalStatus,
)
from src.db.models.charging_request import ChargingRequestStatus
from src.db.models.charging_schedule import ChargingScheduleStatus
from src.db.models.charging_session import ChargingSessionStatus
from src.db.models.notification import NotificationType
from src.db.models.vehicle import Vehicle
from src.repositories.approval_request import ApprovalRequestRepository
from src.repositories.charging_request import ChargingRequestRepository
from src.repositories.charging_schedule import ChargingScheduleRepository
from src.repositories.charging_session import ChargingSessionRepository
from src.repositories.telemetry import GridTelemetryRepository
from src.repositories.user import UserRepository
from src.schemas.approval_request import ApprovalDecision, ApprovalRequestCreate
from src.schemas.audit_log import AuditLogCreate
from src.schemas.charging_session import ChargingSessionUpdate, UnplugRequest
from src.schemas.notification import NotificationCreate
from src.services.audit_log import AuditLogService
from src.services.base import (
    BusinessRuleError,
    InvalidStateError,
    ResourceNotFoundError,
    transaction,
    utc_now,
)
from src.services.charging_session import ChargingSessionService
from src.services.notification import NotificationService
from src.services.verified_decision import (
    VerifiedAcceptanceSource,
    VerifiedDecisionService,
)

EXECUTABLE_SESSION_ACTIONS = {
    ApprovalActionType.REDUCE_POWER,
    ApprovalActionType.PAUSE_CHARGING,
    ApprovalActionType.STOP_CHARGING,
    ApprovalActionType.RESCHEDULE,
}


class ApprovalRequestService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.approvals = ApprovalRequestRepository(session)
        self.users = UserRepository(session)
        self.sessions = ChargingSessionRepository(session)
        self.requests = ChargingRequestRepository(session)
        self.schedules = ChargingScheduleRepository(session)
        self.grid_telemetry = GridTelemetryRepository(session)

    async def create(
        self,
        payload: ApprovalRequestCreate,
        *,
        conversation_id: uuid.UUID | None = None,
    ) -> ApprovalRequest:
        async with transaction(self.session):
            if await self.users.get_active_by_id(payload.user_id) is None:
                raise ResourceNotFoundError("Active user not found")
            if payload.charging_session_id:
                charging_session = await self.sessions.get_by_id(
                    payload.charging_session_id
                )
                if charging_session is None:
                    raise ResourceNotFoundError("Charging session not found")
                charging_request = await self.requests.get_by_id(
                    charging_session.request_id
                ) if charging_session.request_id else None
                vehicle = await self.session.get(Vehicle, charging_session.vehicle_id)
                if (
                    (charging_request is not None and charging_request.user_id != payload.user_id)
                    or (charging_request is None and (vehicle is None or vehicle.user_id != payload.user_id))
                ):
                    raise BusinessRuleError("Session does not belong to approval user")
            if payload.expires_at and payload.expires_at <= utc_now():
                raise BusinessRuleError("expires_at must be in the future")
            effective_conversation_id = conversation_id or payload.conversation_id
            values = payload.model_dump()
            values["conversation_id"] = effective_conversation_id
            approval = await self.approvals.create(values)
            await NotificationService(self.session).create(
                NotificationCreate(
                    user_id=payload.user_id,
                    notification_type=NotificationType.APPROVAL_REQUIRED,
                    title="Cần bạn phê duyệt",
                    content=payload.reason,
                    payload={
                        "approval_id": str(approval.id),
                        "action_type": approval.action_type.value,
                        "conversation_id": (
                            str(effective_conversation_id)
                            if effective_conversation_id
                            else None
                        ),
                    },
                )
            )
            await AuditLogService(self.session).append(
                AuditLogCreate(
                    event_type="approval.requested",
                    entity_type="approval_request",
                    entity_id=str(approval.id),
                    actor_type=payload.trigger_source,
                    description=payload.reason,
                    new_value={
                        "status": approval.status.value,
                        "trigger_source": approval.trigger_source,
                        "trigger_reason": approval.trigger_reason,
                    },
                    event_metadata=approval.trigger_context,
                )
            )
            return approval

    async def list_pending_for_user(
        self, user_id: uuid.UUID
    ) -> list[ApprovalRequest]:
        return await self.approvals.list_pending_for_user(user_id)

    async def list_all_pending(self) -> list[ApprovalRequest]:
        return await self.approvals.list_all_pending()

    async def decide(
        self,
        approval_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: ApprovalDecision,
    ) -> ApprovalRequest:
        async with transaction(self.session):
            approval = await self.approvals.get_pending_by_id_for_user(
                approval_id, user_id
            )
            if approval is None:
                raise ResourceNotFoundError("Pending approval request not found")
            now = utc_now()
            if approval.expires_at and approval.expires_at <= now:
                raise InvalidStateError("Approval request has expired")
            if (
                payload.status == ApprovalStatus.APPROVED
                and approval.trigger_source == "system"
                and approval.trigger_reason == "station_overload"
                and not await self._system_reduction_still_valid(approval, now)
            ):
                approval = await self.approvals.record_decision(
                    approval,
                    status=ApprovalStatus.CANCELLED,
                    response_note=(
                        "Điều kiện tải hoặc cam kết deadline đã thay đổi; "
                        "không áp dụng giảm công suất"
                    ),
                    responded_at=now,
                )
                await NotificationService(self.session).create_once(
                    NotificationCreate(
                        user_id=approval.user_id,
                        notification_type=NotificationType.SYSTEM,
                        title="Không áp dụng giảm công suất",
                        content=(
                            "Agent đã kiểm tra lại dữ liệu thời gian thực và hủy "
                            "phương án vì không còn cần thiết hoặc không còn bảo đảm deadline."
                        ),
                        payload={
                            "event": "overload_reduction_revalidated",
                            "approval_id": str(approval.id),
                        },
                    ),
                    event="overload_reduction_revalidated",
                    entity_key="approval_id",
                    entity_id=str(approval.id),
                )
                await AuditLogService(self.session).append(
                    AuditLogCreate(
                        event_type="approval.cancelled_after_revalidation",
                        entity_type="approval_request",
                        entity_id=str(approval.id),
                        actor_type="system",
                        old_value={"status": ApprovalStatus.PENDING.value},
                        new_value={"status": ApprovalStatus.CANCELLED.value},
                        event_metadata={
                            "trigger_reason": approval.trigger_reason,
                            "revalidation_result": "no_longer_valid",
                        },
                    )
                )
                return approval
            approval = await self.approvals.record_decision(
                approval,
                status=payload.status,
                response_note=payload.response_note,
                responded_at=now,
            )
            await AuditLogService(self.session).append(
                AuditLogCreate(
                    event_type="approval.decided",
                    entity_type="approval_request",
                    entity_id=str(approval.id),
                    actor_type="user",
                    actor_id=user_id,
                    old_value={"status": ApprovalStatus.PENDING.value},
                    new_value={"status": approval.status.value},
                )
            )
            if payload.status == ApprovalStatus.APPROVED:
                await self._execute_session_action(approval)
            return approval

    async def _system_reduction_still_valid(
        self, approval: ApprovalRequest, now: datetime
    ) -> bool:
        if approval.station_id is None or approval.charging_session_id is None:
            return False
        latest = await self.grid_telemetry.get_latest_for_station(approval.station_id)
        if latest is None or latest.power_limit_kw <= 0:
            return False
        if (
            latest.total_load_kw / latest.power_limit_kw
            < Decimal(str(settings.overload_trigger_ratio))
        ):
            return False
        charging_session = await self.sessions.get_by_id(approval.charging_session_id)
        if (
            charging_session is None
            or charging_session.status != ChargingSessionStatus.CHARGING
            or charging_session.request_id is None
        ):
            return False
        request = await self.requests.get_by_id(charging_session.request_id)
        vehicle = await self.session.get(Vehicle, charging_session.vehicle_id)
        if request is None or vehicle is None or request.departure_time <= now:
            return False
        try:
            proposed_power = Decimal(
                str(approval.proposed_value["current_power_kw"])
            )
        except (InvalidOperation, KeyError, TypeError, ValueError):
            return False
        if proposed_power <= 0:
            return False
        current_soc = charging_session.current_soc or Decimal("0")
        remaining_battery = max(
            Decimal("0"),
            vehicle.battery_capacity_kwh
            * (request.target_soc - current_soc)
            / Decimal("100"),
        )
        seconds_needed = (
            remaining_battery
            / (proposed_power * vehicle.charging_efficiency)
            * Decimal("3600")
        )
        return seconds_needed <= Decimal(
            str((request.departure_time - now).total_seconds())
        )

    async def execute_approved_action(
        self,
        approval_id: uuid.UUID,
    ) -> ApprovalRequest:
        """Điểm vào ổn định để API/agent thực thi lại một approval đã duyệt."""

        async with transaction(self.session):
            approval = await self.approvals.get_by_id(approval_id)
            if approval is None:
                raise ResourceNotFoundError("Approval request not found")
            await self._execute_session_action(approval)
            return approval

    async def _execute_session_action(self, approval: ApprovalRequest) -> None:
        if approval.status != ApprovalStatus.APPROVED:
            raise InvalidStateError("Approval request is not approved")
        if approval.executed_at is not None:
            return
        if approval.action_type not in EXECUTABLE_SESSION_ACTIONS:
            # Reschedule/change-charger/partial-charge need the future agent workflow.
            return
        if approval.charging_session_id is None:
            raise BusinessRuleError("A charging session is required for this action")

        if (
            approval.action_type == ApprovalActionType.STOP_CHARGING
            and approval.proposed_value.get("unplug_after_stop") is True
        ):
            actor = await self.users.get_active_by_id(approval.user_id)
            if actor is None:
                raise ResourceNotFoundError("Active user not found")
            await ChargingSessionService(self.session).unplug_session(
                approval.charging_session_id,
                UnplugRequest(
                    event_id=f"approval-unplug:{approval.id}",
                    occurred_at=utc_now(),
                ),
                actor,
            )
            executed_at = utc_now()
            await self.approvals.mark_executed(approval, executed_at)
            await AuditLogService(self.session).append(
                AuditLogCreate(
                    event_type="approval.executed",
                    entity_type="approval_request",
                    entity_id=str(approval.id),
                    actor_type="system",
                    new_value={"executed_at": executed_at.isoformat()},
                    event_metadata={"action_type": "unplug"},
                )
            )
            return

        if approval.action_type == ApprovalActionType.PAUSE_CHARGING:
            update = ChargingSessionUpdate(status=ChargingSessionStatus.PAUSED)
        elif approval.action_type == ApprovalActionType.STOP_CHARGING:
            update = ChargingSessionUpdate(status=ChargingSessionStatus.STOPPED)
        elif approval.action_type == ApprovalActionType.RESCHEDULE:
            await self._execute_reschedule(approval)
            return
        else:
            raw_power = approval.proposed_value.get("current_power_kw")
            try:
                power = Decimal(str(raw_power))
            except (InvalidOperation, TypeError, ValueError) as exc:
                raise BusinessRuleError(
                    "proposed_value.current_power_kw must be a number"
                ) from exc
            if power < 0:
                raise BusinessRuleError("Proposed charging power cannot be negative")
            update = ChargingSessionUpdate(current_power_kw=power)

        await ChargingSessionService(self.session).update(
            approval.charging_session_id, update, actor_source="agent"
        )
        if (
            approval.action_type == ApprovalActionType.STOP_CHARGING
            and approval.proposed_value.get("cancel_schedule") is True
        ):
            charging_session = await self.sessions.get_by_id(
                approval.charging_session_id
            )
            if charging_session is None or charging_session.request_id is None:
                raise ResourceNotFoundError("Charging session request not found")
            charging_request = await self.requests.get_by_id(
                charging_session.request_id
            )
            if charging_request is None:
                raise ResourceNotFoundError(
                    "Charging request not found",
                    detail_code="charging_request_not_found",
                )
            await self.requests.update_status(
                charging_request, ChargingRequestStatus.CANCELLED
            )
            if charging_session.schedule_id is not None:
                schedule = await self.schedules.get_by_id(
                    charging_session.schedule_id
                )
                if schedule is not None and schedule.status in {
                    ChargingScheduleStatus.PROPOSED,
                    ChargingScheduleStatus.CONFIRMED,
                    ChargingScheduleStatus.ACTIVE,
                }:
                    await self.schedules.update_status(
                        schedule, ChargingScheduleStatus.CANCELLED
                    )
        executed_at = utc_now()
        await self.approvals.mark_executed(approval, executed_at)
        await AuditLogService(self.session).append(
            AuditLogCreate(
                event_type="approval.executed",
                entity_type="approval_request",
                entity_id=str(approval.id),
                actor_type="system",
                new_value={"executed_at": executed_at.isoformat()},
                event_metadata={"action_type": approval.action_type.value},
            )
        )

    async def _execute_reschedule(self, approval: ApprovalRequest) -> None:
        """Pause the live session, update its request, and produce a new schedule."""

        from src.schemas.charging_request import ChargingRequestUpdate
        from src.services.charging_request import ChargingRequestService

        if approval.charging_session_id is None:
            raise BusinessRuleError("A charging session is required for reschedule")
        update_values: dict[str, object] = {}
        raw_departure = approval.proposed_value.get("departure_time")
        if raw_departure is not None:
            try:
                update_values["departure_time"] = TypeAdapter(datetime).validate_python(
                    raw_departure
                )
            except ValidationError as exc:
                raise BusinessRuleError(
                    "proposed_value.departure_time must be a valid datetime"
                ) from exc
        raw_target = approval.proposed_value.get("target_soc")
        if raw_target is not None:
            try:
                update_values["target_soc"] = Decimal(str(raw_target))
            except (InvalidOperation, TypeError, ValueError) as exc:
                raise BusinessRuleError(
                    "proposed_value.target_soc must be a number"
                ) from exc
        if not update_values:
            raise BusinessRuleError(
                "target_soc or departure_time is required for reschedule"
            )
        charging_session = await self.sessions.get_by_id(approval.charging_session_id)
        if charging_session is None:
            raise ResourceNotFoundError("Charging session not found")
        now = utc_now()
        charging_request = await self.requests.get_by_id(charging_session.request_id)
        if charging_request is None:
            raise ResourceNotFoundError(
                "Charging request not found",
                detail_code="charging_request_not_found",
            )
        if "target_soc" in update_values:
            if update_values["target_soc"] <= charging_request.current_soc:
                raise BusinessRuleError(
                    "target_soc must exceed current_soc",
                    detail_code="target_soc_not_above_current",
                )

        # Keep a plugged-in car on its current connector. Creating a new
        # simulator session after an in-place edit would duplicate the vehicle.
        if charging_session.status in {
            ChargingSessionStatus.CHARGING,
            ChargingSessionStatus.PAUSED,
        }:
            await ChargingRequestService(self.session).update(
                charging_request.id,
                approval.user_id,
                ChargingRequestUpdate.model_validate(update_values),
                approval_granted=True,
            )
            if "target_soc" in update_values:
                await self.sessions.update(
                    charging_session,
                    {
                        "target_soc": update_values["target_soc"],
                        "target_reached_at": None,
                    },
                )
            executed_at = utc_now()
            await self.approvals.mark_executed(approval, executed_at)
            await AuditLogService(self.session).append(
                AuditLogCreate(
                    event_type="approval.executed",
                    entity_type="approval_request",
                    entity_id=str(approval.id),
                    actor_type="system",
                    new_value={"executed_at": executed_at.isoformat()},
                    event_metadata={"action_type": approval.action_type.value},
                )
            )
            return

        if charging_session.status == ChargingSessionStatus.STARTING:
            await self.sessions.update(
                charging_session,
                {
                    "status": ChargingSessionStatus.UNPLUGGED,
                    "current_power_kw": Decimal("0"),
                    "ended_at": now,
                    "unplugged_at": now,
                    "unplug_event_id": f"reschedule:{approval.id}",
                },
            )
        else:
            raise InvalidStateError("Charging session can no longer be rescheduled")
        if charging_session.schedule_id is not None:
            current_schedule = await self.schedules.get_by_id(
                charging_session.schedule_id
            )
            if (
                current_schedule is not None
                and current_schedule.status == ChargingScheduleStatus.ACTIVE
            ):
                await self.schedules.update_status(
                    current_schedule, ChargingScheduleStatus.CANCELLED
                )
        await self.requests.update_status(charging_request, ChargingRequestStatus.WAITING)
        await ChargingRequestService(self.session).update(
            charging_request.id,
            approval.user_id,
            ChargingRequestUpdate.model_validate(update_values),
            approval_granted=True,
        )
        actor = await self.users.get_active_by_id(approval.user_id)
        if actor is None:
            raise ResourceNotFoundError("Active user not found")
        verified = VerifiedDecisionService(self.session)
        _, _, offers = await verified.recommend(charging_request.id, actor)
        if not offers:
            raise InvalidStateError(
                "Approved reschedule produced no verified charging offer"
            )
        await verified.accept(
            offers[0].id,
            actor,
            acceptance_source=VerifiedAcceptanceSource.APPROVED_RESCHEDULE,
            approval_reference=approval.id,
        )
        executed_at = utc_now()
        await self.approvals.mark_executed(approval, executed_at)
        await AuditLogService(self.session).append(
            AuditLogCreate(
                event_type="approval.executed",
                entity_type="approval_request",
                entity_id=str(approval.id),
                actor_type="system",
                new_value={"executed_at": executed_at.isoformat()},
                event_metadata={"action_type": approval.action_type.value},
            )
        )

    async def expire_pending(self, now: datetime | None = None) -> int:
        async with transaction(self.session):
            return await self.approvals.expire_pending(now or utc_now())
