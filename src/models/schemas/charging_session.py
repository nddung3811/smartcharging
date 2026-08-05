import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field, model_validator

from src.db.models.charging_session import ChargingSessionStatus
from src.models.schemas.common import ORMModel


class ChargingSessionCreate(BaseModel):
    request_id: uuid.UUID
    schedule_id: uuid.UUID | None = None
    charger_id: uuid.UUID
    vehicle_id: uuid.UUID
    start_soc: Decimal | None = Field(
        default=None, ge=0, le=100, max_digits=5, decimal_places=2
    )


class ChargingSessionUpdate(BaseModel):
    status: ChargingSessionStatus | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    end_soc: Decimal | None = Field(
        default=None, ge=0, le=100, max_digits=5, decimal_places=2
    )
    current_power_kw: Decimal | None = Field(
        default=None, ge=0, max_digits=8, decimal_places=2
    )
    delivered_energy_kwh: Decimal | None = Field(
        default=None, ge=0, max_digits=12, decimal_places=3
    )
    actual_cost: Decimal | None = Field(
        default=None, ge=0, max_digits=14, decimal_places=2
    )

    @model_validator(mode="after")
    def validate_window(self) -> "ChargingSessionUpdate":
        if self.started_at and self.ended_at and self.ended_at <= self.started_at:
            raise ValueError("ended_at must be after started_at")
        return self


class ChargingSessionResponse(ORMModel):
    id: uuid.UUID
    request_id: uuid.UUID
    schedule_id: uuid.UUID | None
    charger_id: uuid.UUID
    vehicle_id: uuid.UUID
    status: ChargingSessionStatus
    started_at: datetime | None
    ended_at: datetime | None
    start_soc: Decimal | None
    end_soc: Decimal | None
    current_power_kw: Decimal
    delivered_energy_kwh: Decimal
    actual_cost: Decimal | None
    created_at: datetime
    updated_at: datetime


class ChargingSessionListResponse(BaseModel):
    items: list[ChargingSessionResponse]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    pages: int = Field(ge=0)
