import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field, model_validator

from src.db.models.charging_request import (
    ChargingRequestSource,
    ChargingRequestStatus,
)
from src.models.schemas.common import ORMModel


class ChargingRequestBase(BaseModel):
    vehicle_id: uuid.UUID
    current_soc: Decimal = Field(ge=0, le=100, max_digits=5, decimal_places=2)
    target_soc: Decimal = Field(gt=0, le=100, max_digits=5, decimal_places=2)
    earliest_start_time: datetime
    departure_time: datetime
    note: str | None = None

    @model_validator(mode="after")
    def validate_request(self) -> "ChargingRequestBase":
        if self.target_soc <= self.current_soc:
            raise ValueError("target_soc must be greater than current_soc")
        if self.departure_time <= self.earliest_start_time:
            raise ValueError("departure_time must be after earliest_start_time")
        return self


class ChargingRequestCreate(ChargingRequestBase):
    source: ChargingRequestSource = ChargingRequestSource.FORM


class ChargingRequestUpdate(BaseModel):
    target_soc: Decimal | None = Field(
        default=None, gt=0, le=100, max_digits=5, decimal_places=2
    )
    earliest_start_time: datetime | None = None
    departure_time: datetime | None = None
    note: str | None = None


class ChargingRequestStatusUpdate(BaseModel):
    status: ChargingRequestStatus


class ChargingRequestResponse(ChargingRequestBase, ORMModel):
    id: uuid.UUID
    user_id: uuid.UUID
    required_energy_kwh: Decimal | None
    priority: int
    status: ChargingRequestStatus
    source: ChargingRequestSource
    created_at: datetime
    updated_at: datetime


class ChargingRequestListResponse(BaseModel):
    items: list[ChargingRequestResponse]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    pages: int = Field(ge=0)
