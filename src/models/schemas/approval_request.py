import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from src.db.models.approval_request import ApprovalActionType, ApprovalStatus
from src.models.schemas.common import ORMModel


class ApprovalRequestCreate(BaseModel):
    user_id: uuid.UUID
    charging_session_id: uuid.UUID | None = None
    station_id: uuid.UUID | None = None
    conversation_id: uuid.UUID | None = None
    action_type: ApprovalActionType
    reason: str = Field(min_length=1)
    old_value: dict[str, Any] | None = None
    proposed_value: dict[str, Any]
    requested_by: str = Field(default="system", min_length=1, max_length=50)
    trigger_source: Literal["user", "system"] = "user"
    trigger_reason: str | None = Field(default=None, max_length=100)
    trigger_context: dict[str, Any] | None = None
    expires_at: datetime | None = None


class ApprovalDecision(BaseModel):
    status: Literal[
        ApprovalStatus.APPROVED,
        ApprovalStatus.REJECTED,
    ]
    response_note: str | None = None


class ApprovalRequestResponse(ApprovalRequestCreate, ORMModel):
    id: uuid.UUID
    status: ApprovalStatus
    response_note: str | None
    responded_at: datetime | None
    executed_at: datetime | None
    created_at: datetime


class ApprovalRequestListResponse(BaseModel):
    items: list[ApprovalRequestResponse]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    pages: int = Field(ge=0)
