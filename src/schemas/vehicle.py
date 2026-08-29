import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.core.connectors import ConnectorType
from src.schemas.catalog import VehicleModelResponse
from src.schemas.common import ORMModel


class VehicleCreate(BaseModel):
    """Resident-controlled fields. Technical data always comes from the catalog."""

    model_config = ConfigDict(extra="forbid")

    vehicle_model_id: uuid.UUID
    license_plate: str | None = Field(default=None, min_length=1, max_length=30)

    @field_validator("license_plate", mode="before")
    @classmethod
    def normalize_license_plate(cls, value: str | None) -> str | None:
        return _normalize_license_plate(value)


class VehicleUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    license_plate: str | None = Field(default=None, min_length=1, max_length=30)
    is_active: bool | None = None

    @field_validator("license_plate", mode="before")
    @classmethod
    def normalize_license_plate(cls, value: str | None) -> str | None:
        return _normalize_license_plate(value)


class VehicleResponse(ORMModel):
    id: uuid.UUID
    user_id: uuid.UUID
    vehicle_model_id: uuid.UUID
    vehicle_model: VehicleModelResponse
    license_plate: str | None
    current_soc: Decimal | None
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
    return normalized or None
