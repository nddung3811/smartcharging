from datetime import datetime
from typing import Annotated, Any, Optional
from uuid import UUID

from langchain_core.tools import InjectedToolArg, tool
from sqlalchemy.ext.asyncio import AsyncSession

from src.agents.tools._common import run_tool, success
from src.db.models.approval_request import ApprovalActionType, ApprovalStatus
from src.models.schemas.approval_request import (
    ApprovalDecision,
    ApprovalRequestCreate,
    ApprovalRequestResponse,
)
from src.services.approval_request import ApprovalRequestService


@tool
async def create_approval_request(
    action_type: ApprovalActionType,
    reason: str,
    proposed_value: dict[str, Any],
    charging_session_id: Optional[UUID]= None,
    old_value: Optional[dict[str, Any]]= None,
    expires_at: Optional[datetime] = None,
    conversation_id: Optional[UUID] = None,
    station_id: Optional[UUID] = None,
    trigger_source: str = "user",
    trigger_reason: Optional[str] = None,
    trigger_context: Optional[dict[str, Any]] = None,
    *,
    user_id: Annotated[UUID, InjectedToolArg],
    db: Annotated[AsyncSession, InjectedToolArg],
) -> dict[str, Any]:
    """Tạo yêu cầu để user hiện tại phê duyệt một action nhạy cảm.

    Args:
        action_type: Loại action cần phê duyệt.
        reason: Lý do cần thực hiện action.
        proposed_value: Giá trị hoặc thay đổi được đề xuất.
        charging_session_id: Phiên sạc liên quan, nếu có.
        old_value: Giá trị hiện tại trước thay đổi, nếu có.
        expires_at: Thời điểm yêu cầu hết hạn, nếu có.
    """

    async def operation() -> dict[str, Any]:
        payload = ApprovalRequestCreate(
            user_id=user_id,
            charging_session_id=charging_session_id,
            station_id=station_id,
            conversation_id=conversation_id,
            action_type=action_type,
            reason=reason,
            old_value=old_value,
            proposed_value=proposed_value,
            requested_by="agent",
            trigger_source=trigger_source,
            trigger_reason=trigger_reason,
            trigger_context=trigger_context,
            expires_at=expires_at,
        )
        approval = await ApprovalRequestService(db).create(
            payload, conversation_id=conversation_id
        )
        return success(ApprovalRequestResponse.model_validate(approval))

    return await run_tool(operation)


async def _decide(
    approval_request_id: UUID,
    user_id: UUID,
    db: AsyncSession,
    status: ApprovalStatus,
    response_note: Optional[str],
) -> dict[str, Any]:
    approval = await ApprovalRequestService(db).decide(
        approval_request_id,
        user_id,
        ApprovalDecision(status=status, response_note=response_note),
    )
    return success(ApprovalRequestResponse.model_validate(approval))


@tool
async def approve_action(
    approval_request_id: UUID,
    response_note: Optional[str] = None,
    *,
    user_id: Annotated[UUID, InjectedToolArg],
    db: Annotated[AsyncSession, InjectedToolArg],
) -> dict[str, Any]:
    """Phê duyệt approval request đang chờ của user hiện tại.

    Args:
        approval_request_id: ID yêu cầu phê duyệt.
        response_note: Ghi chú phản hồi tùy chọn.
    """

    return await run_tool(
        lambda: _decide(
            approval_request_id,
            user_id,
            db,
            ApprovalStatus.APPROVED,
            response_note,
        )
    )


@tool
async def reject_action(
    approval_request_id: UUID,
    response_note: Optional[str] = None,
    *,
    user_id: Annotated[UUID, InjectedToolArg],
    db: Annotated[AsyncSession, InjectedToolArg],
) -> dict[str, Any]:
    """Từ chối approval request đang chờ của user hiện tại.

    Args:
        approval_request_id: ID yêu cầu phê duyệt.
        response_note: Ghi chú phản hồi tùy chọn.
    """

    return await run_tool(
        lambda: _decide(
            approval_request_id,
            user_id,
            db,
            ApprovalStatus.REJECTED,
            response_note,
        )
    )
