from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StrictInt, model_validator

from src.domain.charging import ConnectorType


def _reject_boolean_number(value: object) -> object:
    if isinstance(value, bool):
        raise ValueError("boolean values are not valid numeric inputs")
    return value


ApiFloat = Annotated[float, BeforeValidator(_reject_boolean_number)]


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
    latitude: ApiFloat = Field(ge=-90, le=90)
    longitude: ApiFloat = Field(ge=-180, le=180)
    connector_type: ConnectorType
    required_energy_kwh: ApiFloat = Field(gt=0)
    max_power_kw: ApiFloat = Field(gt=0)
    energy_deadline_minute: StrictInt | None = Field(default=None, ge=0)
    energy_deadline_at: datetime | None = None
    candidate_limit: StrictInt = Field(default=10, ge=1, le=10)

    @model_validator(mode="after")
    def deadline_is_present(self) -> "LocationRecommendationRequest":
        if self.energy_deadline_minute is None and self.energy_deadline_at is None:
            raise ValueError("energy_deadline_at or energy_deadline_minute is required")
        return self


class VehicleRequestDerivation(ProductModel):
    vehicle_id: str = Field(pattern=r"[a-z0-9][a-z0-9-]*")
    current_soc_percent: ApiFloat = Field(ge=0, le=100)
    target_soc_percent: ApiFloat = Field(ge=0, le=100)
    charging_mode: Literal["DC"] = "DC"


class ChargingAdmissionRequest(ProductModel):
    occurred_minute: StrictInt = Field(ge=0)


class ChargingObservationRequest(ProductModel):
    occurred_minute: StrictInt = Field(ge=0)
    remaining_energy_kwh: ApiFloat = Field(ge=0)
