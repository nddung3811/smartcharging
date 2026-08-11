import uuid
from datetime import datetime
from decimal import Decimal, InvalidOperation

from pydantic import TypeAdapter, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models.approval_request import (
    ApprovalActionType,
    ApprovalRequest,
    ApprovalStatus,
)
from src.db.models.charging_session import ChargingSessionStatus
from src.db.models.notification import NotificationType
from src.models.schemas.approval_request import ApprovalDecision, ApprovalRequestCreate
from src.models.schemas.audit_log import AuditLogCreate
from src.models.schemas.charging_session import ChargingSessionUpdate
from src.models.schemas.notification import NotificationCreate
from src.repositories.approval_request import ApprovalRequestRepository
from src.repositories.charging_request import ChargingRequestRepository
from src.repositories.charging_session import ChargingSessionRepository
from src.repositories.user import UserRepository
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

    async def create(self, payload: ApprovalRequestCreate) -> ApprovalRequest:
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
                )
                if charging_request is None or charging_request.user_id != payload.user_id:
                    raise BusinessRuleError("Session does not belong to approval user")
            if payload.expires_at and payload.expires_at <= utc_now():
                raise BusinessRuleError("expires_at must be in the future")
            approval = await self.approvals.create(payload.model_dump())
            await NotificationService(self.session).create(
                NotificationCreate(
                    user_id=payload.user_id,
                    notification_type=NotificationType.APPROVAL_REQUIRED,
                    title="Cần bạn phê duyệt",
                    content=payload.reason,
                    payload={
                        "approval_id": str(approval.id),
                        "action_type": approval.action_type.value,
                    },
                )
            )
            await AuditLogService(self.session).append(
                AuditLogCreate(
                    event_type="approval.requested",
                    entity_type="approval_request",
                    entity_id=str(approval.id),
                    actor_type=payload.requested_by,
                    description=payload.reason,
                    new_value={"status": approval.status.value},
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
            approval.charging_session_id, update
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

        from src.db.models.charging_request import ChargingRequestStatus
        from src.models.schemas.charging_request import ChargingRequestUpdate
        from src.services.charging_request import ChargingRequestService
        from src.services.smart_charging import SmartChargingService

        if approval.charging_session_id is None:
            raise BusinessRuleError("A charging session is required for reschedule")
        raw_departure = approval.proposed_value.get("departure_time")
        try:
            departure_time = TypeAdapter(datetime).validate_python(raw_departure)
        except ValidationError as exc:
            raise BusinessRuleError(
                "proposed_value.departure_time is required for reschedule"
            ) from exc
        charging_session = await self.sessions.get_by_id(approval.charging_session_id)
        if charging_session is None:
            raise ResourceNotFoundError("Charging session not found")
        await ChargingSessionService(self.session).update(
            charging_session.id,
            ChargingSessionUpdate(status=ChargingSessionStatus.PAUSED),
        )
        charging_request = await self.requests.get_by_id(charging_session.request_id)
        if charging_request is None:
            raise ResourceNotFoundError("Charging request not found")
        await self.requests.update_status(charging_request, ChargingRequestStatus.WAITING)
        await ChargingRequestService(self.session).update(
            charging_request.id,
            approval.user_id,
            ChargingRequestUpdate(departure_time=departure_time),
        )
        actor = await self.users.get_active_by_id(approval.user_id)
        if actor is None:
            raise ResourceNotFoundError("Active user not found")
        await SmartChargingService(self.session).optimize_request(
            charging_request.id,
            actor,
            idempotency_key=f"approval:{approval.id}",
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
