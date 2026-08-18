import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from src.db.models.charging_session import ChargingSessionStatus
from src.models.schemas.common import ORMModel


class ChargingSessionCreate(BaseModel):
    """Internal compatibility contract; normal sessions start through plug-in."""
    request_id: uuid.UUID | None = None
    schedule_id: uuid.UUID | None = None
    charger_id: uuid.UUID
    connector_id: uuid.UUID
    station_id: uuid.UUID
    vehicle_id: uuid.UUID
    start_soc: Decimal = Field(ge=0, le=100)
    current_soc: Decimal = Field(ge=0, le=100)
    target_soc: Decimal = Field(gt=0, le=100)
    pricing_snapshot: dict
    plug_in_event_id: str


class ChargingSessionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: ChargingSessionStatus | None = None
    current_power_kw: Decimal | None = Field(default=None, ge=0)


class PlugInRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    vehicle_id: uuid.UUID
    start_soc: Decimal | None = Field(default=None, ge=0, le=100)
    target_soc: Decimal | None = Field(default=None, gt=0, le=100)
    event_id: str = Field(min_length=1, max_length=100)
    occurred_at: datetime
    source: str = Field(default="simulator", min_length=1, max_length=30)


class SessionTickRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    measured_at: datetime
    power_kw: Decimal | None = Field(default=None, ge=0)
    meter_energy_kwh: Decimal | None = Field(default=None, ge=0)
    measured_soc: Decimal | None = Field(default=None, ge=0, le=100)


class UnplugRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: str = Field(min_length=1, max_length=100)
    occurred_at: datetime


class ChargingSessionResponse(ORMModel):
    id: uuid.UUID
    request_id: uuid.UUID | None
    schedule_id: uuid.UUID | None
    station_id: uuid.UUID
    charger_id: uuid.UUID
    connector_id: uuid.UUID
    vehicle_id: uuid.UUID
    status: ChargingSessionStatus
    plugged_at: datetime | None
    started_at: datetime | None
    ended_at: datetime | None
    target_reached_at: datetime | None
    charging_completed_at: datetime | None
    unplugged_at: datetime | None
    start_soc: Decimal | None
    current_soc: Decimal | None
    target_soc: Decimal
    end_soc: Decimal | None
    current_power_kw: Decimal
    delivered_energy_kwh: Decimal
    energy_fee: Decimal
    idle_fee: Decimal
    total_amount: Decimal | None
    actual_cost: Decimal | None
    currency: str
    soc_source: str
    session_source: str
    created_at: datetime
    updated_at: datetime


class LiveChargingSummary(BaseModel):
    session: ChargingSessionResponse
    estimated_current_total: Decimal
    energy_fee: Decimal
    idle_fee: Decimal
    estimated_completion_at: datetime | None


class ChargingSessionListResponse(BaseModel):
    items: list[ChargingSessionResponse]
    total: int = Field(ge=0)
