from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from src.domain.charging import ConnectorType


class ProductModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class ChatRequest(ProductModel):
    request_id: str = Field(pattern=r"[A-Za-z0-9][A-Za-z0-9._-]*")
    utterance: str = Field(min_length=1)


class AcceptRequest(ProductModel):
    utterance: str = Field(default="Accept this option", min_length=1)


class DemoControlRequest(ProductModel):
    action: Literal["reset", "fault"]


class LocationRecommendationRequest(ProductModel):
    request_id: str = Field(pattern=r"[A-Za-z0-9][A-Za-z0-9._-]*")
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    connector_type: ConnectorType
    required_energy_kwh: float = Field(gt=0)
    max_power_kw: float = Field(gt=0)
    energy_deadline_minute: int = Field(gt=614)
    candidate_limit: int = Field(default=10, ge=1, le=10)


class VehicleRequestDerivation(ProductModel):
    vehicle_id: str = Field(pattern=r"[a-z0-9][a-z0-9-]*")
    current_soc_percent: float = Field(ge=0, le=100)
    target_soc_percent: float = Field(ge=0, le=100)
    charging_mode: Literal["DC"] = "DC"


class ChargingAdmissionRequest(ProductModel):
    occurred_minute: int = Field(ge=0)


class ChargingObservationRequest(ProductModel):
    occurred_minute: int = Field(ge=0)
    remaining_energy_kwh: float = Field(ge=0)
