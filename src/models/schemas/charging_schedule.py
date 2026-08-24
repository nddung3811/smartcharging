import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field, model_validator

from src.core.config import settings
from src.db.models.charging_schedule import ChargingScheduleStatus
from src.models.schemas.common import ORMModel
from src.models.schemas.schedule_slot import ScheduleSlotCreate, ScheduleSlotResponse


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
    expected_energy_kwh: Decimal = Field(
        gt=0, max_digits=10, decimal_places=3
    )
    expected_final_soc: Decimal = Field(
        gt=0, le=100, max_digits=5, decimal_places=2
    )
    expected_cost: Decimal | None = Field(
        default=None, ge=0, max_digits=14, decimal_places=2
    )
    optimization_method: str = Field(default="heuristic", min_length=1, max_length=50)
    optimization_reason: dict[str, Any] | None = None
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=100)

    @model_validator(mode="after")
    def validate_window(self) -> "ChargingScheduleBase":
        if self.planned_end_time <= self.planned_start_time:
            raise ValueError("planned_end_time must be after planned_start_time")
        return self


class ChargingScheduleCreate(ChargingScheduleBase):
    slots: list[ScheduleSlotCreate] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_slots(self) -> "ChargingScheduleCreate":
        sequence_numbers = [slot.sequence_number for slot in self.slots]
        if len(sequence_numbers) != len(set(sequence_numbers)):
            raise ValueError("slot sequence_number values must be unique")

        for slot in self.slots:
            if slot.start_time < self.planned_start_time:
                raise ValueError("slot cannot start before the schedule")
            if slot.end_time > self.planned_end_time:
                raise ValueError("slot cannot end after the schedule")

        sorted_slots = sorted(self.slots, key=lambda slot: slot.start_time)
        for previous, current in zip(sorted_slots, sorted_slots[1:]):
            if current.start_time < previous.end_time:
                raise ValueError("schedule slots cannot overlap")

        return self


class ChargingScheduleStatusUpdate(BaseModel):
    status: ChargingScheduleStatus


class ChargingScheduleConfirm(BaseModel):
    station_id: uuid.UUID | None = None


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


class ChargingScheduleListResponse(BaseModel):
    items: list[ChargingScheduleResponse]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    pages: int = Field(ge=0)
