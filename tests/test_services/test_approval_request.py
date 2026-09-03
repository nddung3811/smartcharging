import uuid
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

import src.services.approval_request as approval_module
import src.services.charging_request as charging_request_module
from src.db.models.approval_request import ApprovalActionType, ApprovalStatus
from src.db.models.charging_request import ChargingRequestStatus
from src.db.models.charging_schedule import ChargingScheduleStatus
from src.db.models.charging_session import ChargingSessionStatus
from src.schemas.approval_request import ApprovalRequestCreate
from src.services.approval_request import ApprovalRequestService
from src.services.verified_decision import VerifiedAcceptanceSource


@pytest.mark.asyncio
async def test_approval_notification_links_to_originating_conversation(
    monkeypatch,
) -> None:
    session = MagicMock()
    session.in_transaction.return_value = True
    service = ApprovalRequestService(session)
    user_id = uuid.uuid4()
    conversation_id = uuid.uuid4()
    approval = SimpleNamespace(
        id=uuid.uuid4(),
        action_type=ApprovalActionType.PAUSE_CHARGING,
        status=ApprovalStatus.PENDING,
        trigger_source="user",
        trigger_reason=None,
        trigger_context=None,
    )
    service.users.get_active_by_id = AsyncMock(
        return_value=SimpleNamespace(id=user_id)
    )
    service.approvals.create = AsyncMock(return_value=approval)
    notification_create = AsyncMock()
    audit_append = AsyncMock()
    monkeypatch.setattr(
        approval_module,
        "NotificationService",
        lambda session: SimpleNamespace(create=notification_create),
    )
    monkeypatch.setattr(
        approval_module,
        "AuditLogService",
        lambda session: SimpleNamespace(append=audit_append),
    )

    await service.create(
        ApprovalRequestCreate(
            user_id=user_id,
            action_type=ApprovalActionType.PAUSE_CHARGING,
            reason="Xác nhận tạm dừng",
            proposed_value={},
            requested_by="agent",
        ),
        conversation_id=conversation_id,
    )

    notification = notification_create.await_args.args[0]
    assert notification.payload["approval_id"] == str(approval.id)
    assert notification.payload["conversation_id"] == str(conversation_id)
    audit_append.assert_awaited_once()


@pytest.mark.asyncio
async def test_approved_stop_with_cancel_flag_cancels_request_and_schedule(
    monkeypatch,
) -> None:
    session = MagicMock()
    session.in_transaction.return_value = True
    service = ApprovalRequestService(session)
    request_id = uuid.uuid4()
    schedule_id = uuid.uuid4()
    charging_session_id = uuid.uuid4()
    approval = SimpleNamespace(
        id=uuid.uuid4(),
        status=ApprovalStatus.APPROVED,
        executed_at=None,
        action_type=ApprovalActionType.STOP_CHARGING,
        charging_session_id=charging_session_id,
        proposed_value={"cancel_schedule": True},
    )
    charging_session = SimpleNamespace(
        id=charging_session_id,
        request_id=request_id,
        schedule_id=schedule_id,
    )
    charging_request = SimpleNamespace(id=request_id)
    schedule = SimpleNamespace(
        id=schedule_id,
        status=ChargingScheduleStatus.ACTIVE,
    )
    session_update = AsyncMock()
    audit_append = AsyncMock()
    monkeypatch.setattr(
        approval_module,
        "ChargingSessionService",
        lambda session: SimpleNamespace(update=session_update),
    )
    monkeypatch.setattr(
        approval_module,
        "AuditLogService",
        lambda session: SimpleNamespace(append=audit_append),
    )
    service.sessions.get_by_id = AsyncMock(return_value=charging_session)
    service.requests.get_by_id = AsyncMock(return_value=charging_request)
    service.requests.update_status = AsyncMock(return_value=charging_request)
    service.schedules.get_by_id = AsyncMock(return_value=schedule)
    service.schedules.update_status = AsyncMock(return_value=schedule)
    service.approvals.mark_executed = AsyncMock(return_value=approval)

    await service._execute_session_action(approval)

    service.requests.update_status.assert_awaited_once_with(
        charging_request,
        ChargingRequestStatus.CANCELLED,
    )
    service.schedules.update_status.assert_awaited_once_with(
        schedule,
        ChargingScheduleStatus.CANCELLED,
    )


@pytest.mark.asyncio
async def test_reschedule_target_is_compared_with_user_provided_request_soc(
    monkeypatch,
) -> None:
    service = ApprovalRequestService(MagicMock())
    request_id = uuid.uuid4()
    session_id = uuid.uuid4()
    user_id = uuid.uuid4()
    charging_session = SimpleNamespace(
        id=session_id,
        request_id=request_id,
        status=ChargingSessionStatus.CHARGING,
        current_soc=Decimal("90"),
    )
    charging_request = SimpleNamespace(
        id=request_id,
        current_soc=Decimal("10"),
    )
    approval = SimpleNamespace(
        id=uuid.uuid4(),
        charging_session_id=session_id,
        proposed_value={"target_soc": "80"},
        user_id=user_id,
        action_type=ApprovalActionType.RESCHEDULE,
    )
    charging_request_service = SimpleNamespace(update=AsyncMock())
    audit_service = SimpleNamespace(append=AsyncMock())
    service.sessions.get_by_id = AsyncMock(return_value=charging_session)
    service.sessions.update = AsyncMock(return_value=charging_session)
    service.requests.get_by_id = AsyncMock(return_value=charging_request)
    service.approvals.mark_executed = AsyncMock()
    monkeypatch.setattr(
        charging_request_module,
        "ChargingRequestService",
        lambda session: charging_request_service,
    )
    monkeypatch.setattr(
        approval_module,
        "AuditLogService",
        lambda session: audit_service,
    )

    await service._execute_reschedule(approval)

    update_call = charging_request_service.update.await_args
    assert update_call.args[:2] == (request_id, user_id)
    assert update_call.args[2].target_soc == Decimal("80")
    assert update_call.kwargs["approval_granted"] is True
    session_values = service.sessions.update.await_args.args[1]
    assert session_values["target_soc"] == Decimal("80")


@pytest.mark.asyncio
async def test_approved_starting_reschedule_uses_verified_recommend_and_accept(
    monkeypatch,
) -> None:
    session = MagicMock()
    session.in_transaction.return_value = True
    service = ApprovalRequestService(session)
    request_id = uuid.uuid4()
    session_id = uuid.uuid4()
    schedule_id = uuid.uuid4()
    user_id = uuid.uuid4()
    approval_id = uuid.uuid4()
    offer_id = uuid.uuid4()
    charging_session = SimpleNamespace(
        id=session_id,
        request_id=request_id,
        schedule_id=schedule_id,
        status=ChargingSessionStatus.STARTING,
    )
    charging_request = SimpleNamespace(
        id=request_id,
        current_soc=Decimal("20"),
    )
    approval = SimpleNamespace(
        id=approval_id,
        charging_session_id=session_id,
        proposed_value={"target_soc": "80"},
        user_id=user_id,
        action_type=ApprovalActionType.RESCHEDULE,
    )
    actor = SimpleNamespace(id=user_id)
    current_schedule = SimpleNamespace(
        id=schedule_id,
        status=ChargingScheduleStatus.CONFIRMED,
    )
    request_update = AsyncMock()
    verified = SimpleNamespace(
        recommend=AsyncMock(
            return_value=("VERIFIED_FEASIBLE", "ok", [SimpleNamespace(id=offer_id)])
        ),
        accept=AsyncMock(),
    )
    audit_append = AsyncMock()

    service.sessions.get_by_id = AsyncMock(return_value=charging_session)
    service.sessions.update = AsyncMock(return_value=charging_session)
    service.requests.get_by_id = AsyncMock(return_value=charging_request)
    service.requests.update_status = AsyncMock(return_value=charging_request)
    service.schedules.get_by_id = AsyncMock(return_value=current_schedule)
    service.users.get_active_by_id = AsyncMock(return_value=actor)
    service.approvals.mark_executed = AsyncMock(return_value=approval)
    monkeypatch.setattr(
        charging_request_module,
        "ChargingRequestService",
        lambda session: SimpleNamespace(update=request_update),
    )
    monkeypatch.setattr(
        approval_module,
        "VerifiedDecisionService",
        lambda session: verified,
    )
    monkeypatch.setattr(
        approval_module,
        "AuditLogService",
        lambda session: SimpleNamespace(append=audit_append),
    )

    await service._execute_reschedule(approval)

    verified.recommend.assert_awaited_once_with(request_id, actor)
    verified.accept.assert_awaited_once_with(
        offer_id,
        actor,
        acceptance_source=VerifiedAcceptanceSource.APPROVED_RESCHEDULE,
        approval_reference=approval_id,
    )
    service.sessions.update.assert_awaited_once()
    service.requests.update_status.assert_awaited_once_with(
        charging_request,
        ChargingRequestStatus.WAITING,
    )
    request_update.assert_awaited_once()
    service.approvals.mark_executed.assert_awaited_once()
    audit_append.assert_awaited_once()
