import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

import src.services.approval_request as approval_module
from src.db.models.approval_request import ApprovalActionType, ApprovalStatus
from src.db.models.charging_request import ChargingRequestStatus
from src.db.models.charging_schedule import ChargingScheduleStatus
from src.models.schemas.approval_request import ApprovalRequestCreate
from src.services.approval_request import ApprovalRequestService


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
    service.users.get_active_by_id = AsyncMock(return_value=SimpleNamespace(id=user_id))
    service.approvals.create = AsyncMock(return_value=approval)
    notification_create = AsyncMock()
    audit_append = AsyncMock()
    monkeypatch.setattr(
        approval_module,
        "NotificationService",
        lambda _: SimpleNamespace(create=notification_create),
    )
    monkeypatch.setattr(
        approval_module,
        "AuditLogService",
        lambda _: SimpleNamespace(append=audit_append),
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
        id=schedule_id, status=ChargingScheduleStatus.ACTIVE
    )
    session_update = AsyncMock()
    audit_append = AsyncMock()
    monkeypatch.setattr(
        approval_module,
        "ChargingSessionService",
        lambda _: SimpleNamespace(update=session_update),
    )
    monkeypatch.setattr(
        approval_module,
        "AuditLogService",
        lambda _: SimpleNamespace(append=audit_append),
    )
    service.sessions.get_by_id = AsyncMock(return_value=charging_session)
    service.requests.get_by_id = AsyncMock(return_value=charging_request)
    service.requests.update_status = AsyncMock(return_value=charging_request)
    service.schedules.get_by_id = AsyncMock(return_value=schedule)
    service.schedules.update_status = AsyncMock(return_value=schedule)
    service.approvals.mark_executed = AsyncMock(return_value=approval)

    await service._execute_session_action(approval)

    service.requests.update_status.assert_awaited_once_with(
        charging_request, ChargingRequestStatus.CANCELLED
    )
    service.schedules.update_status.assert_awaited_once_with(
        schedule, ChargingScheduleStatus.CANCELLED
    )
