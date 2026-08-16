import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field

from src.models.schemas.common import ORMModel


class GridConfigBase(BaseModel):
    station_id: uuid.UUID
    name: str = Field(min_length=1, max_length=100)
    site_power_limit_kw: Decimal = Field(
        gt=0, max_digits=10, decimal_places=2
    )
    reserved_power_kw: Decimal = Field(
        default=Decimal("0.00"), ge=0, max_digits=10, decimal_places=2
    )
    configuration: dict[str, Any] | None = None


class GridConfigCreate(GridConfigBase):
    pass


class GridConfigUpdate(BaseModel):
    site_power_limit_kw: Decimal | None = Field(
        default=None, gt=0, max_digits=10, decimal_places=2
    )
    reserved_power_kw: Decimal | None = Field(
        default=None, ge=0, max_digits=10, decimal_places=2
    )
    is_active: bool | None = None
    configuration: dict[str, Any] | None = None


class GridConfigResponse(GridConfigBase, ORMModel):
    id: uuid.UUID
    is_active: bool
    created_at: datetime
    updated_at: datetime


class GridConfigListResponse(BaseModel):
    items: list[GridConfigResponse]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    pages: int = Field(ge=0)


class GridTelemetryCreate(BaseModel):
    station_id: uuid.UUID
    measured_at: datetime
    base_load_kw: Decimal = Field(ge=0, max_digits=10, decimal_places=2)
    ev_load_kw: Decimal = Field(ge=0, max_digits=10, decimal_places=2)
    total_load_kw: Decimal = Field(ge=0, max_digits=10, decimal_places=2)
    power_limit_kw: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    source: str = Field(default="simulator", min_length=1, max_length=50)
    raw_payload: dict[str, Any] | None = None


class GridTelemetryResponse(GridTelemetryCreate, ORMModel):
    id: int


class GridTelemetryListResponse(BaseModel):
    items: list[GridTelemetryResponse]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    pages: int = Field(ge=0)
