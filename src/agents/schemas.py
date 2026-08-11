from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from src.core.timezone import ensure_app_timezone

AgentIntent = Literal[
    "create_charging_request",
    "optimize_charging_request",
    "view_charging_schedule",
    "list_user_vehicles",
    "cancel_charging_request",
    "approve_action",
    "reject_action",
    "request_sensitive_action",
    "general_question",
    "unknown",
]

class IntentClassification(BaseModel):
    """
    Structured output dùng cho node phân loại ý định người dùng.
    """

    intent: AgentIntent

class ChargingRequestExtraction(BaseModel):
    """
    Structured output dùng để trích xuất dữ liệu yêu cầu sạc
    từ ngôn ngữ tự nhiên của người dùng.
    Fieald nào người dùng chưa cung cấp thì để None.
    """

    vehicle_id: UUID | None = None
    current_soc: int | None = Field(
        default=None,
        ge=0,
        le=100,
    )

    target_soc: int | None = Field(
        default=None,
        ge=0,
        le=100,
    )

    departure_time: datetime | None = None

    @field_validator("departure_time")
    @classmethod
    def normalize_departure_timezone(cls, value: datetime | None) -> datetime | None:
        """Interpret user-facing times in the application's GMT+7 timezone."""

        return ensure_app_timezone(value) if value is not None else None

class ScheduleQueryExtraction(BaseModel):
    """
    Dữ liệu cần thiết khi người dùng muốn xem lịch sạc.
    """

    charging_request_id: UUID | None = None
    charging_schedule_id: UUID | None = None
    vehicle_id: UUID | None = None
    scope: Literal["current", "history"] = "current"

class CancelChargingRequestExtraction(BaseModel):
    """
    Dữ liệu cần thiết khi người dùng muốn hủy yêu cầu sạc.
    """

    charging_request_id: UUID | None = None
    vehicle_id: UUID | None = None

class ApprovalActionExtraction(BaseModel):
    """
    Dữ liệu dùng cho intent approve/reject một ApprovalRequest.
    """

    approval_request_id: UUID | None = None
    decision: Literal["approve", "reject"] | None = None


class SensitiveActionExtraction(BaseModel):
    """Dữ liệu cho action nhạy cảm tác động tới phiên sạc đang chạy."""

    action_type: Literal[
        "reduce_power",
        "pause_charging",
        "stop_charging",
        "reschedule",
    ]
    charging_session_id: UUID | None = None
    proposed_power_kw: Decimal | None = Field(default=None, ge=0)
    proposed_value: dict[str, Any] = Field(default_factory=dict)
    reason: str | None = None


class ApprovalResume(BaseModel):
    """Payload duy nhất frontend được phép cung cấp khi resume HITL."""

    decision: Literal["approve", "reject"]
    response_note: str | None = None
