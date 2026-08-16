import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.models.schemas.catalog import VehicleModelResponse
from src.models.schemas.common import ORMModel


class VehicleCreate(BaseModel):
    """Resident-controlled fields. Technical data always comes from the catalog."""

    model_config = ConfigDict(extra="forbid")

    vehicle_model_id: uuid.UUID
    license_plate: str | None = Field(default=None, min_length=1, max_length=30)
    note: str | None = Field(default=None, max_length=1000)
    default_target_soc: Decimal = Field(default=Decimal("80"), gt=0, le=100)

    @field_validator("license_plate", mode="before")
    @classmethod
    def normalize_license_plate(cls, value: str | None) -> str | None:
        return _normalize_license_plate(value)


class VehicleUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    license_plate: str | None = Field(default=None, min_length=1, max_length=30)
    note: str | None = Field(default=None, max_length=1000)
    default_target_soc: Decimal | None = Field(default=None, gt=0, le=100)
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
    note: str | None
    default_target_soc: Decimal
    current_soc: Decimal | None
    is_active: bool
    created_at: datetime
    updated_at: datetime

    # Immutable snapshots retained for deterministic optimization/history.
    battery_capacity_kwh: Decimal
    max_charging_power_kw: Decimal
    connector_type: str
    charging_efficiency: Decimal


class VehicleListResponse(BaseModel):
    items: list[VehicleResponse]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    pages: int = Field(ge=0)


def _normalize_license_plate(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = " ".join(value.strip().upper().split())
    return normalized or None
