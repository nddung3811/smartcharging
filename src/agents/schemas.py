from datetime import datetime
from decimal import Decimal
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from src.core.timezone import ensure_app_timezone

AgentIntent = Literal[
    "create_charging_request",
    "update_charging_request",
    "optimize_charging_request",
    "view_charging_schedule",
    "find_nearby_stations",
    "get_station_realtime",
    "get_directions",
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

    vehicle_id: Optional[UUID] = None
    station_id: Optional[UUID] = None
    station_query: Optional[str] = Field(default=None, max_length=200)
    current_soc: Optional[int] = Field(
        default=None,
        ge=0,
        le=100,
    )

    target_soc: Optional[int] = Field(
        default=None,
        ge=0,
        le=100,
    )

    departure_time: Optional[datetime] = None
    charge_immediately: Optional[bool] = None

    @field_validator("vehicle_id", "station_id", mode="before")
    @classmethod
    def ignore_vehicle_choice_as_uuid(cls, value: object) -> object:
        """Validator trước khi Pydantic cố parse value thành UUID.
        Nếu LLM đưa "1" hay "VF8" hoặc biển số vào vehicle_id -> None, backend sẽ xử lý sau.
        """

        if value is None or isinstance(value, UUID):
            return value
        try:
            return UUID(str(value))
        except (TypeError, ValueError, AttributeError):
            return None

    @field_validator("departure_time")
    @classmethod
    def normalize_departure_timezone(cls, value: Optional[datetime]) -> Optional[datetime]:
        """Chuẩn hóa hiển thị thời gian cho người dùng theo múi giờ GMT+7."""

        return ensure_app_timezone(value) if value is not None else None


class ChargingRequestUpdateExtraction(BaseModel):
    """Only the mutable fields of an existing charging request."""

    charging_request_id: Optional[UUID] = None
    vehicle_id: Optional[UUID] = None
    target_soc: Optional[int] = Field(default=None, gt=0, le=100)
    departure_time: Optional[datetime] = None

    @field_validator("charging_request_id", "vehicle_id", mode="before")
    @classmethod
    def ignore_human_choice_as_uuid(cls, value: object) -> object:
        if value is None or isinstance(value, UUID):
            return value
        try:
            return UUID(str(value))
        except (TypeError, ValueError, AttributeError):
            return None

    @field_validator("departure_time")
    @classmethod
    def normalize_departure_timezone(cls, value: Optional[datetime]) -> Optional[datetime]:
        return ensure_app_timezone(value) if value is not None else None

class ScheduleQueryExtraction(BaseModel):
    """
    Dữ liệu cần thiết khi người dùng muốn xem lịch sạc.
    """

    charging_request_id: Optional[UUID] = None
    charging_schedule_id: Optional[UUID] = None
    vehicle_id: Optional[UUID] = None
    scope: Literal["current", "history"] = "current"

    @field_validator(
        "charging_request_id", "charging_schedule_id", "vehicle_id", mode="before"
    )
    @classmethod
    def ignore_human_labels_as_uuid(cls, value: object) -> object:
        """Names, plates and ordinals are resolved by trusted backend context."""

        if value is None or isinstance(value, UUID):
            return value
        try:
            return UUID(str(value))
        except (TypeError, ValueError, AttributeError):
            return None


class NearbyStationQueryExtraction(BaseModel):
    """Bán kính do người dùng nói rõ; None để dùng cấu hình hồ sơ."""

    radius_km: Optional[Decimal] = Field(default=None, gt=0, le=200)


class StationInformationExtraction(BaseModel):
    """Tên, mã hoặc ID của trạm cần xem trạng thái realtime."""

    station_id: Optional[UUID] = None
    station_query: Optional[str] = Field(default=None, max_length=200)

    @field_validator("station_id", mode="before")
    @classmethod
    def ignore_station_name_as_uuid(cls, value: object) -> object:
        if value is None or isinstance(value, UUID):
            return value
        try:
            return UUID(str(value))
        except (TypeError, ValueError, AttributeError):
            return None

class CancelChargingRequestExtraction(BaseModel):
    """
    Dữ liệu cần thiết khi người dùng muốn hủy yêu cầu sạc.
    """

    charging_request_id: Optional[UUID] = None
    vehicle_id: Optional[UUID] = None

    @field_validator("charging_request_id", "vehicle_id", mode="before")
    @classmethod
    def ignore_human_choice_as_uuid(cls, value: object) -> object:
        if value is None or isinstance(value, UUID):
            return value
        try:
            return UUID(str(value))
        except (TypeError, ValueError, AttributeError):
            return None


class ApprovalActionExtraction(BaseModel):
    """
    Dữ liệu dùng cho intent approve/reject một ApprovalRequest.
    """

    approval_request_id: Optional[UUID] = None
    decision: Optional[Literal["approve", "reject"]] = None


class SensitiveActionExtraction(BaseModel):
    """Dữ liệu cho action nhạy cảm tác động tới phiên sạc đang chạy."""

    action_type: Literal[
        "reduce_power",
        "pause_charging",
        "stop_charging",
        "reschedule",
    ]
    charging_session_id: Optional[UUID] = None
    proposed_power_kw: Optional[Decimal] = Field(default=None, ge=0)
    proposed_value: dict[str, Any] = Field(default_factory=dict)
    reason: Optional[str] = None


class ApprovalResume(BaseModel):
    """Payload duy nhất frontend được phép cung cấp khi resume HITL."""

    decision: Literal["approve", "reject"]
    response_note: Optional[str] = None
