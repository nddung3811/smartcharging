import uuid
from datetime import datetime
from typing import Annotated, Any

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
    charging_session_id: uuid.UUID | None = None,
    old_value: dict[str, Any] | None = None,
    expires_at: datetime | None = None,
    *,
    user_id: Annotated[uuid.UUID, InjectedToolArg],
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
            action_type=action_type,
            reason=reason,
            old_value=old_value,
            proposed_value=proposed_value,
            requested_by="agent",
            expires_at=expires_at,
        )
        approval = await ApprovalRequestService(db).create(payload)
        return success(ApprovalRequestResponse.model_validate(approval))

    return await run_tool(operation)


async def _decide(
    approval_request_id: uuid.UUID,
    user_id: uuid.UUID,
    db: AsyncSession,
    status: ApprovalStatus,
    response_note: str | None,
) -> dict[str, Any]:
    approval = await ApprovalRequestService(db).decide(
        approval_request_id,
        user_id,
        ApprovalDecision(status=status, response_note=response_note),
    )
    return success(ApprovalRequestResponse.model_validate(approval))


@tool
async def approve_action(
    approval_request_id: uuid.UUID,
    response_note: str | None = None,
    *,
    user_id: Annotated[uuid.UUID, InjectedToolArg],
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
    approval_request_id: uuid.UUID,
    response_note: str | None = None,
    *,
    user_id: Annotated[uuid.UUID, InjectedToolArg],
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
