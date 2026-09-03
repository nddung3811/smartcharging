import re
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.core.connectors import ConnectorType
from src.schemas.catalog import VehicleModelResponse
from src.schemas.common import ORMModel


class VehicleCreate(BaseModel):
    """Resident-controlled fields. Technical data always comes from the catalog."""

    model_config = ConfigDict(extra="forbid")

    vehicle_model_id: uuid.UUID
    license_plate: str = Field(min_length=10, max_length=10, examples=["30A-123.45"])

    @field_validator("license_plate", mode="before")
    @classmethod
    def normalize_license_plate(cls, value: str) -> str:
        normalized = _normalize_license_plate(value)
        if normalized is None:
            raise ValueError("License plate is required")
        return normalized


class VehicleUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    license_plate: str | None = Field(default=None, min_length=1, max_length=30)
    is_active: bool | None = None

    @field_validator("license_plate", mode="before")
    @classmethod
    def normalize_license_plate(cls, value: str | None) -> str | None:
        return _normalize_license_plate(value)


class VehicleSocUpdate(BaseModel):
    """A resident-confirmed battery observation, separate from profile edits."""

    model_config = ConfigDict(extra="forbid")

    current_soc: Decimal = Field(ge=0, le=100, max_digits=5, decimal_places=2)
    observed_at: datetime | None = None
    source: Literal["manual"] = "manual"

    @field_validator("observed_at")
    @classmethod
    def require_timezone(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("observed_at must include a timezone offset")
        return value


class VehicleResponse(ORMModel):
    id: uuid.UUID
    user_id: uuid.UUID
    vehicle_model_id: uuid.UUID
    vehicle_model: VehicleModelResponse
    license_plate: str | None
    current_soc: Decimal | None
    soc_observed_at: datetime | None = None
    soc_source: str | None = None
    is_active: bool
    created_at: datetime
    updated_at: datetime

    # Immutable snapshots retained for deterministic optimization/history.
    battery_capacity_kwh: Decimal
    max_charging_power_kw: Decimal
    connector_type: ConnectorType
    charging_efficiency: Decimal
    energy_consumption_kwh_per_100_km: Decimal
def _normalize_license_plate(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = " ".join(value.strip().upper().split())
    if not normalized:
        return None
    if not re.fullmatch(r"\d{2}[A-Z]-\d{3}\.\d{2}", normalized):
        raise ValueError("License plate must match format 30A-123.45")
    return normalized
