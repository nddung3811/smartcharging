import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field, model_validator

from src.core.connectors import ConnectorType
from src.db.models.charger import ConnectorStatus
from src.db.models.station import StationStatus
from src.schemas.catalog import ChargerTypeResponse
from src.schemas.common import ORMModel


class ChargerMixItem(BaseModel):
    charger_type_id: uuid.UUID
    quantity: int = Field(ge=0, le=200)


class StationBase(BaseModel):
    code: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=120)
    address: str | None = Field(default=None, max_length=255)
    latitude: Decimal = Field(ge=-90, le=90, decimal_places=6)
    longitude: Decimal = Field(ge=-180, le=180, decimal_places=6)
    timezone: str = "Asia/Ho_Chi_Minh"
    grid_power_limit_kw: Decimal = Field(gt=0)
    reserved_power_kw: Decimal = Field(default=Decimal("0"), ge=0)
    operating_hours: dict[str, Any] | None = None

    @model_validator(mode="after")
    def validate_grid(self) -> "StationBase":
        if self.reserved_power_kw >= self.grid_power_limit_kw:
            raise ValueError("reserved_power_kw must be below grid_power_limit_kw")
        return self


class StationProvisionCreate(StationBase):
    charger_mix: list[ChargerMixItem]
    status: StationStatus = StationStatus.DRAFT
    idempotency_key: str | None = Field(default=None, max_length=100)


class StationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    address: str | None = Field(default=None, max_length=255)
    latitude: Decimal | None = Field(default=None, ge=-90, le=90)
    longitude: Decimal | None = Field(default=None, ge=-180, le=180)
    grid_power_limit_kw: Decimal | None = Field(default=None, gt=0)
    reserved_power_kw: Decimal | None = Field(default=None, ge=0)
    operating_hours: dict[str, Any] | None = None
    status: StationStatus | None = None


class ConnectorResponse(ORMModel):
    id: uuid.UUID
    connector_number: int
    connector_type: ConnectorType
    max_power_kw: Decimal
    current_power_kw: Decimal
    status: ConnectorStatus
    last_seen_at: datetime | None


class ProvisionedChargerResponse(ORMModel):
    id: uuid.UUID
    code: str
    name: str | None
    max_power_kw: Decimal
    charger_type: ChargerTypeResponse
    connectors: list[ConnectorResponse]


class StationResponse(StationBase, ORMModel):
    id: uuid.UUID
    status: StationStatus
    chargers: list[ProvisionedChargerResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class NearbyStationResponse(StationResponse):
    straight_line_distance_km: Decimal
    route_distance_km: Decimal | None = None
    route_duration_minutes: Decimal | None = None
    route_source: str | None = None
    route_reason_code: str | None = None


class StationForecastResponse(BaseModel):
    """Dự báo mức chiếm dụng trạm tại thời điểm tài xế tới nơi.

    Trả kèm khoảng tin cậy và nguồn gốc mô hình: con số dự báo đơn lẻ dễ bị
    hiểu nhầm là chắc chắn, mà đây là ước lượng thống kê.
    """

    station_id: uuid.UUID
    capacity: int
    busy_now: int
    free_now: int
    lead_minutes: int

    predicted_busy: float
    predicted_free: float
    busy_low: float
    busy_high: float
    probability_free: float

    label: str
    level: str
    trend_available: bool
    data_provenance: str
