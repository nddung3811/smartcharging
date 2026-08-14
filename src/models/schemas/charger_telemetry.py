import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field

from src.models.schemas.common import ORMModel


class ChargerTelemetryCreate(BaseModel):
    charger_id: uuid.UUID
    connector_id: uuid.UUID | None = None
    charging_session_id: uuid.UUID | None = None
    measured_at: datetime
    status: str | None = Field(default=None, max_length=30)
    power_kw: Decimal | None = Field(
        default=None, ge=0, max_digits=8, decimal_places=2
    )
    voltage: Decimal | None = Field(default=None, max_digits=8, decimal_places=2)
    current_amp: Decimal | None = Field(default=None, max_digits=8, decimal_places=2)
    energy_kwh: Decimal | None = Field(
        default=None, ge=0, max_digits=12, decimal_places=3
    )
    soc: Decimal | None = Field(
        default=None, ge=0, le=100, max_digits=5, decimal_places=2
    )
    connector_temperature: Decimal | None = Field(
        default=None, max_digits=8, decimal_places=2
    )
    raw_payload: dict[str, Any] | None = None


class ChargerTelemetryResponse(ChargerTelemetryCreate, ORMModel):
    id: int


class ChargerTelemetryListResponse(BaseModel):
    items: list[ChargerTelemetryResponse]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    pages: int = Field(ge=0)
