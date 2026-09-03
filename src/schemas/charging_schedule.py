import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field, model_validator

from src.core.config import settings
from src.db.models.charging_schedule import ChargingScheduleStatus
from src.schemas.common import ORMModel
from src.schemas.schedule_slot import ScheduleSlotResponse


class ChargingScheduleBase(BaseModel):
    request_id: uuid.UUID
    charger_id: uuid.UUID
    station_id: uuid.UUID
    connector_id: uuid.UUID
    route_distance_km: Decimal | None = Field(default=None, ge=0)
    route_duration_minutes: Decimal | None = Field(default=None, ge=0)
    route_source: str | None = None
    version: int = Field(default=1, gt=0)
    planned_start_time: datetime
    planned_end_time: datetime
    arrival_due_at: datetime
    hold_until: datetime
    released_at: datetime | None = None
    release_reason: str | None = Field(default=None, max_length=40)
    expected_energy_kwh: Decimal = Field(
        gt=0, max_digits=10, decimal_places=3
    )
    expected_final_soc: Decimal = Field(
        gt=0, le=100, max_digits=5, decimal_places=2
    )
    expected_cost: Decimal | None = Field(
        default=None, ge=0, max_digits=14, decimal_places=2
    )
    optimization_method: str = Field(min_length=1, max_length=50)
    optimization_reason: dict[str, Any] | None = None
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=100)

    @model_validator(mode="after")
    def validate_window(self) -> "ChargingScheduleBase":
        if self.planned_end_time <= self.planned_start_time:
            raise ValueError("planned_end_time must be after planned_start_time")
        if self.hold_until <= self.arrival_due_at:
            raise ValueError("hold_until must be after arrival_due_at")
        if (self.released_at is None) != (self.release_reason is None):
            raise ValueError("released_at and release_reason must be set together")
        return self


class ChargingScheduleResponse(ChargingScheduleBase, ORMModel):
    id: uuid.UUID
    status: ChargingScheduleStatus
    slots: list[ScheduleSlotResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
    proposal_expires_at: datetime | None = None

    @model_validator(mode="after")
    def derive_proposal_expiry(self) -> "ChargingScheduleResponse":
        if self.status == ChargingScheduleStatus.PROPOSED:
            self.proposal_expires_at = self.created_at + timedelta(
                seconds=settings.proposal_ttl_seconds
            )
        return self


class HoldExtensionRequest(BaseModel):
    minutes: int = Field(ge=1, le=30)


class HoldExtensionAcceptance(HoldExtensionRequest):
    idempotency_key: str = Field(min_length=1, max_length=100)
    accepted_fee_vnd: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    accept_fee: bool

    @model_validator(mode="after")
    def require_explicit_acceptance(self) -> "HoldExtensionAcceptance":
        if not self.accept_fee:
            raise ValueError("accept_fee must be true")
        return self


class HoldExtensionQuote(BaseModel):
    schedule_id: uuid.UUID
    minutes: int
    rate_vnd_per_minute: Decimal
    fee_vnd: Decimal
    currency: str = "VND"
    current_hold_until: datetime
    extended_hold_until: datetime
