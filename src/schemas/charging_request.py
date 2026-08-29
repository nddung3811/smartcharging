import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field, model_validator

from src.core.connectors import ConnectorType
from src.db.models.charging_request import (
    ChargingRequestSource,
    ChargingRequestStatus,
)
from src.schemas.common import ORMModel


class ChargingConnectorCapability(BaseModel):
    connector_type: ConnectorType
    max_power_kw: Decimal = Field(gt=0)


class ChargingRequestBase(BaseModel):
    vehicle_id: uuid.UUID
    current_soc: Decimal = Field(ge=0, le=100, max_digits=5, decimal_places=2)
    target_soc: Decimal = Field(gt=0, le=100, max_digits=5, decimal_places=2)
    earliest_start_time: datetime
    departure_time: datetime | None = None
    charge_immediately: bool = False
    note: str | None = None
    origin_latitude: Decimal | None = Field(default=None, ge=-90, le=90)
    origin_longitude: Decimal | None = Field(default=None, ge=-180, le=180)
    location_accuracy_m: Decimal | None = Field(default=None, ge=0)
    location_observed_at: datetime | None = None
    preferred_station_id: uuid.UUID | None = None
    max_search_radius_km: Decimal = Field(default=Decimal("10"), gt=0, le=10)

    @model_validator(mode="after")
    def validate_request(self) -> "ChargingRequestBase":
        if self.target_soc <= self.current_soc:
            raise ValueError("target_soc must be greater than current_soc")
        if not self.charge_immediately and self.departure_time is None:
            raise ValueError("departure_time is required for optimized charging")
        if self.departure_time is not None and self.departure_time <= self.earliest_start_time:
            raise ValueError("departure_time must be after earliest_start_time")
        if (self.origin_latitude is None) != (self.origin_longitude is None):
            raise ValueError("origin latitude and longitude must be supplied together")
        return self


class ChargingRequestCreate(ChargingRequestBase):
    source: ChargingRequestSource = ChargingRequestSource.FORM


class ChargingRequestUpdate(BaseModel):
    target_soc: Decimal | None = Field(
        default=None, gt=0, le=100, max_digits=5, decimal_places=2
    )
    earliest_start_time: datetime | None = None
    departure_time: datetime | None = None
    note: str | None = None


class ChargingRequestStatusUpdate(BaseModel):
    status: ChargingRequestStatus


class ChargingRequestResponse(ChargingRequestBase, ORMModel):
    departure_time: datetime
    id: uuid.UUID
    user_id: uuid.UUID
    required_energy_kwh: Decimal | None
    connector_capabilities: list[ChargingConnectorCapability]
    priority: int
    status: ChargingRequestStatus
    source: ChargingRequestSource
    created_at: datetime
    updated_at: datetime
