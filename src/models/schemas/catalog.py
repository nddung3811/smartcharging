import uuid
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field

from src.db.models.catalog import CatalogStatus, ChargingMode
from src.models.schemas.common import ORMModel


class VehicleModelResponse(ORMModel):
    id: uuid.UUID
    code: str
    manufacturer: str
    display_name: str
    variant: str | None
    battery_capacity_kwh: Decimal
    max_ac_power_kw: Decimal | None
    max_dc_power_kw: Decimal | None
    connector_types: list[str]
    charging_efficiency: Decimal
    energy_consumption_kwh_per_100_km: Decimal
    source: str
    specification_version: int
    status: CatalogStatus


class ChargerTypeResponse(ORMModel):
    id: uuid.UUID
    code: str
    display_name: str
    charging_mode: ChargingMode
    rated_power_kw: Decimal
    connector_count: int
    connector_type: str
    connector_max_power_kw: Decimal
    power_sharing_policy: dict[str, Any]
    specification_version: int
    status: CatalogStatus


class CatalogStatusUpdate(BaseModel):
    status: CatalogStatus


class VehicleModelCreate(BaseModel):
    code: str = Field(min_length=1, max_length=50)
    manufacturer: str = Field(min_length=1, max_length=80)
    display_name: str = Field(min_length=1, max_length=120)
    variant: str | None = None
    battery_capacity_kwh: Decimal = Field(gt=0)
    max_ac_power_kw: Decimal | None = Field(default=None, gt=0)
    max_dc_power_kw: Decimal | None = Field(default=None, gt=0)
    connector_types: list[str]
    charging_efficiency: Decimal = Field(default=Decimal("0.9"), gt=0, le=1)
    energy_consumption_kwh_per_100_km: Decimal = Field(default=Decimal("20"), gt=0)
    source: str
    specification_version: int = Field(default=1, gt=0)
    status: CatalogStatus = CatalogStatus.DRAFT


class ChargerTypeCreate(BaseModel):
    code: str = Field(min_length=1, max_length=50)
    display_name: str = Field(min_length=1, max_length=120)
    charging_mode: ChargingMode
    rated_power_kw: Decimal = Field(gt=0)
    connector_count: int = Field(gt=0)
    connector_type: str
    connector_max_power_kw: Decimal = Field(gt=0)
    power_sharing_policy: dict[str, Any]
    source: str
    specification_version: int = Field(default=1, gt=0)
    status: CatalogStatus = CatalogStatus.DRAFT
