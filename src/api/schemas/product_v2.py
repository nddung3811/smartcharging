from datetime import datetime
from typing import Literal

from pydantic import Field, StrictInt

from src.api.schemas.product import ApiFloat, ProductModel
from src.domain.charging import ConnectorType


class CreateDriverRequest(ProductModel):
    utterance: str = Field(min_length=1, max_length=2_000)
    defer_optimization: bool = False


class ResetDriverDemo(ProductModel):
    confirmation: Literal["RESET_MY_DEMO"]


class OperatorLogin(ProductModel):
    username: str = Field(default="operator@p036.local", min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=256)


class DriverRegistration(ProductModel):
    email: str = Field(min_length=5, max_length=320)
    display_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=10, max_length=256)
    legacy_session_id: str | None = Field(default=None, max_length=64)
    legacy_session_token: str | None = Field(default=None, max_length=256)


class DriverLogin(ProductModel):
    email: str = Field(min_length=5, max_length=320)
    password: str = Field(min_length=1, max_length=256)


class SubmitDriverSelection(ProductModel):
    station_id: str = Field(pattern=r"[A-Za-z0-9][A-Za-z0-9._-]*", max_length=80)
    expected_version: StrictInt = Field(ge=1)


class CreateReservation(ProductModel):
    offer_id: str = Field(pattern=r"[A-Za-z0-9][A-Za-z0-9._:-]*", max_length=100)
    expected_request_version: StrictInt = Field(ge=1)


class CheckInReservation(ProductModel):
    expected_version: StrictInt = Field(ge=1)


class CancelReservation(ProductModel):
    expected_version: StrictInt = Field(ge=1)
    reason: str = Field(default="DRIVER_CANCELLED", min_length=3, max_length=80)


class OperatorReservationCommand(ProductModel):
    action: Literal["EXTEND", "RELEASE"]
    expected_version: StrictInt = Field(ge=1)
    reason: str = Field(min_length=3, max_length=200)
    extension_minutes: StrictInt = Field(default=10, ge=1, le=30)


class StartChargingSession(ProductModel):
    source_kind: Literal["SIMULATION"] = "SIMULATION"


class DurableChargingObservation(ProductModel):
    source_event_id: str = Field(min_length=1, max_length=120)
    status: Literal["CONNECTED", "CHARGING", "PAUSED", "COMPLETED", "FAULTED", "CANCELLED"]
    delivered_energy_kwh: ApiFloat = Field(ge=0)
    power_kw: ApiFloat | None = Field(default=None, ge=0)
    observed_at: datetime | None = None
    expected_version: StrictInt = Field(ge=1)


class SetDriverLocation(ProductModel):
    latitude: ApiFloat = Field(ge=-90, le=90)
    longitude: ApiFloat = Field(ge=-180, le=180)
    connector_type: ConnectorType
    required_energy_kwh: ApiFloat = Field(gt=0)
    max_power_kw: ApiFloat = Field(gt=0)
    energy_deadline_at: datetime
    candidate_limit: StrictInt = Field(default=10, ge=1, le=10)
    expected_version: StrictInt = Field(ge=1)


class RuntimeReoptimizationTrigger(ProductModel):
    event_id: str = Field(min_length=1, max_length=120)
    reason: Literal["CHARGER_FAULT", "RUNTIME_STATE_CHANGED", "ROLLING_TICK"]
    request_id: str | None = Field(default=None, max_length=80)
    payload: dict = Field(default_factory=dict)


class ExplainDriverOffer(ProductModel):
    station_id: str = Field(pattern=r"[A-Za-z0-9][A-Za-z0-9._-]*", max_length=80)


class ContinueDriverConversation(ProductModel):
    utterance: str = Field(min_length=1, max_length=2_000)


class ContinueOperatorConversation(ProductModel):
    utterance: str = Field(min_length=1, max_length=2_000)
