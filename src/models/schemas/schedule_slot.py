import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field, model_validator

from src.models.schemas.common import ORMModel


class ScheduleSlotBase(BaseModel):
    start_time: datetime
    end_time: datetime
    planned_power_kw: Decimal = Field(ge=0, max_digits=8, decimal_places=2)
    planned_energy_kwh: Decimal = Field(ge=0, max_digits=10, decimal_places=3)
    electricity_price: Decimal | None = Field(
        default=None, ge=0, max_digits=14, decimal_places=4
    )
    estimated_cost: Decimal | None = Field(
        default=None, ge=0, max_digits=14, decimal_places=2
    )
    sequence_number: int = Field(gt=0)

    @model_validator(mode="after")
    def validate_window(self) -> "ScheduleSlotBase":
        if self.end_time <= self.start_time:
            raise ValueError("end_time must be after start_time")
        return self


class ScheduleSlotCreate(ScheduleSlotBase):
    pass


class ScheduleSlotResponse(ScheduleSlotBase, ORMModel):
    id: int
    schedule_id: uuid.UUID
    created_at: datetime


class ScheduleSlotListResponse(BaseModel):
    items: list[ScheduleSlotResponse]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    pages: int = Field(ge=0)
