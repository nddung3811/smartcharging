import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import AliasChoices, BaseModel, ConfigDict, Field

from src.schemas.common import ORMModel


class ChargerTelemetryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    charger_id: uuid.UUID
    connector_id: uuid.UUID | None = None
    charging_session_id: uuid.UUID | None = None
    occurred_at: datetime = Field(validation_alias=AliasChoices("occurred_at", "measured_at"))
    source: str = Field(default="operator_api", min_length=1, max_length=50)
    source_event_id: str = Field(min_length=1, max_length=120)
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
    raw_payload: dict[str, Any] = Field(default_factory=dict)


class ChargerTelemetryResponse(ChargerTelemetryCreate, ORMModel):
    id: int
    received_at: datetime
    processing_status: str
    processing_reason: str | None
