import uuid
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field, field_validator

from src.core.connectors import ConnectorType, normalize_connector
from src.db.models.catalog import CatalogStatus, ChargingMode
from src.schemas.common import ORMModel


class VehicleModelResponse(ORMModel):
    id: uuid.UUID
    code: str
    manufacturer: str
    display_name: str
    variant: str | None
    battery_capacity_kwh: Decimal
    max_ac_power_kw: Decimal | None
    max_dc_power_kw: Decimal | None
    connector_types: list[ConnectorType]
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
    connector_type: ConnectorType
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
    connector_types: list[ConnectorType] = Field(min_length=1)
    charging_efficiency: Decimal = Field(default=Decimal("0.9"), gt=0, le=1)
    energy_consumption_kwh_per_100_km: Decimal = Field(default=Decimal("20"), gt=0)
    source: str
    specification_version: int = Field(default=1, gt=0)
    status: CatalogStatus = CatalogStatus.DRAFT

    @field_validator("connector_types", mode="before")
    @classmethod
    def normalize_connector_types(cls, value: object) -> list[ConnectorType]:
        if not isinstance(value, list) or not value:
            raise ValueError("connector_types must contain at least one connector")
        connectors = [normalize_connector(item) for item in value]
        if len(connectors) != len(set(connectors)):
            raise ValueError("connector_types must not contain duplicates")
        return connectors


class ChargerTypeCreate(BaseModel):
    code: str = Field(min_length=1, max_length=50)
    display_name: str = Field(min_length=1, max_length=120)
    charging_mode: ChargingMode
    rated_power_kw: Decimal = Field(gt=0)
    connector_count: int = Field(gt=0)
    connector_type: ConnectorType
    connector_max_power_kw: Decimal = Field(gt=0)
    power_sharing_policy: dict[str, Any]
    source: str
    specification_version: int = Field(default=1, gt=0)
    status: CatalogStatus = CatalogStatus.DRAFT

    @field_validator("connector_type", mode="before")
    @classmethod
    def normalize_connector_type(cls, value: object) -> ConnectorType:
        return normalize_connector(value)
