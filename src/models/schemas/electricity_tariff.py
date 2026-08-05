import uuid
from datetime import datetime, time
from decimal import Decimal

from pydantic import BaseModel, Field, model_validator

from src.models.schemas.common import ORMModel


class ElectricityTariffBase(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    day_of_week: int = Field(ge=0, le=6)
    start_time: time
    end_time: time
    price_per_kwh: Decimal = Field(ge=0, max_digits=14, decimal_places=4)
    tariff_type: str = Field(min_length=1, max_length=30)
    effective_from: datetime
    effective_to: datetime | None = None

    @model_validator(mode="after")
    def validate_windows(self) -> "ElectricityTariffBase":
        if self.end_time <= self.start_time:
            raise ValueError("end_time must be after start_time")
        if self.effective_to and self.effective_to <= self.effective_from:
            raise ValueError("effective_to must be after effective_from")
        return self


class ElectricityTariffCreate(ElectricityTariffBase):
    pass


class ElectricityTariffUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    day_of_week: int | None = Field(default=None, ge=0, le=6)
    start_time: time | None = None
    end_time: time | None = None
    price_per_kwh: Decimal | None = Field(
        default=None, ge=0, max_digits=14, decimal_places=4
    )
    tariff_type: str | None = Field(default=None, min_length=1, max_length=30)
    effective_from: datetime | None = None
    effective_to: datetime | None = None
    is_active: bool | None = None


class ElectricityTariffResponse(ElectricityTariffBase, ORMModel):
    id: uuid.UUID
    is_active: bool
    created_at: datetime


class ElectricityTariffListResponse(BaseModel):
    items: list[ElectricityTariffResponse]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    pages: int = Field(ge=0)
