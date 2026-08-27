from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator

from src.core.timezone import ensure_app_timezone


class ChargingRequestExtraction(BaseModel):
    """
    Structured output dùng để trích xuất dữ liệu yêu cầu sạc
    từ ngôn ngữ tự nhiên của người dùng.
    Fieald nào người dùng chưa cung cấp thì để None.
    """

    model_config = ConfigDict(extra="forbid")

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
    use_selected_station: bool = False
    station_constraint_strength: Optional[Literal["required", "preferred"]] = None

    @field_validator("station_id", mode="before")
    @classmethod
    def ignore_station_choice_as_uuid(cls, value: object) -> object:
        """Only accept a real station UUID; names are resolved by the backend."""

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

    @field_validator("charging_request_id", "charging_schedule_id", "vehicle_id", mode="before")
    @classmethod
    def ignore_human_labels_as_uuid(cls, value: object) -> object:
        """Names, plates and ordinals are resolved by trusted backend context."""

        if value is None or isinstance(value, UUID):
            return value
        try:
            return UUID(str(value))
        except (TypeError, ValueError, AttributeError):
            return None


class StationResultFilters(BaseModel):
    """Trusted predicates supported by the nearby-station presentation layer."""

    model_config = ConfigDict(extra="forbid")

    min_available_connectors: Optional[int] = Field(default=None, ge=0)
    has_available_connectors: Optional[bool] = None


class StationResultSelection(BaseModel):
    """Validated filter/sort/ordinal operations over trusted station rows."""

    model_config = ConfigDict(extra="forbid")

    filters: StationResultFilters = Field(default_factory=StationResultFilters)
    sort_by: Literal["distance", "available_connectors", "name"] = "distance"
    sort_order: Literal["asc", "desc"] = "asc"
    ordinal: Optional[int] = Field(default=None, ge=1, le=10)


class NearbyStationQueryExtraction(BaseModel):
    """Radius plus validated presentation operations requested by the user."""

    model_config = ConfigDict(extra="forbid")

    radius_km: Optional[Decimal] = Field(default=None, gt=0, le=200)
    limit: Optional[int] = Field(default=None, ge=1, le=10)
    result_selection: Optional[StationResultSelection] = None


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
    Dữ liệu dùng để approve/reject một ApprovalRequest.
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


class _PendingActionBase(BaseModel):
    """Checkpoint-safe contract shared by every approval action."""

    model_config = ConfigDict(extra="forbid")

    charging_session_id: str
    reason: str
    proposed_value: dict[str, Any] = Field(default_factory=dict)
    current_power_kw: str = ""
    station_id: Optional[str] = None
    expires_at: Optional[str] = None
    cancel_schedule: bool = False


class ReducePowerAction(_PendingActionBase):
    action_type: Literal["reduce_power"]

    @field_validator("proposed_value")
    @classmethod
    def require_power(cls, value: dict[str, Any]) -> dict[str, Any]:
        if "current_power_kw" not in value:
            raise ValueError("current_power_kw is required")
        return value


class PauseChargingAction(_PendingActionBase):
    action_type: Literal["pause_charging"]


class StopChargingAction(_PendingActionBase):
    action_type: Literal["stop_charging"]


class RescheduleAction(_PendingActionBase):
    action_type: Literal["reschedule"]

    @field_validator("proposed_value")
    @classmethod
    def require_changes(cls, value: dict[str, Any]) -> dict[str, Any]:
        if not value:
            raise ValueError("reschedule changes are required")
        return value


PendingAction = Annotated[
    ReducePowerAction | PauseChargingAction | StopChargingAction | RescheduleAction,
    Field(discriminator="action_type"),
]
PENDING_ACTION_ADAPTER = TypeAdapter(PendingAction)


def validate_pending_action(value: Any) -> dict[str, Any]:
    """Validate untrusted/action-building data and return a JSON-safe payload."""

    return PENDING_ACTION_ADAPTER.validate_python(value).model_dump(mode="json", exclude_none=True)
