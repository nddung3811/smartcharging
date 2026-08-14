"""Strict M2.3 recommendation DTOs and field-by-field result mappings."""

from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StrictFloat, StrictInt

from src.application.recommendation_inputs import (
    CommittedPlanInput,
    RecommendationChargerInput,
    RecommendationEVRequestInput,
    RecommendationRequestInput,
    RecommendationSnapshotInput,
    RecommendationStationInput,
)
from src.recommendation import RecommendationOption


class RecommendationBaselinePolicyValue(StrEnum):
    NEAREST_STATION = "NEAREST_STATION"
    LEAST_LOADED = "LEAST_LOADED"
    EARLIEST_COMPLETION = "EARLIEST_COMPLETION"


class RecommendationConnectorTypeValue(StrEnum):
    CCS2 = "CCS2"
    CHADEMO = "CHADEMO"


class RecommendationChargerStatusValue(StrEnum):
    AVAILABLE = "AVAILABLE"
    FAULTED = "FAULTED"


class RecommendationReasonCodeValue(StrEnum):
    TRAVEL_TIME = "TRAVEL_TIME"
    CURRENT_LOAD = "CURRENT_LOAD"
    ESTIMATED_COMPLETION = "ESTIMATED_COMPLETION"


PositiveFiniteFloat = Annotated[StrictFloat, Field(gt=0, allow_inf_nan=False)]
NonNegativeStrictInt = Annotated[StrictInt, Field(ge=0)]
PositiveStrictInt = Annotated[StrictInt, Field(ge=1)]


class ClosedRequestModel(BaseModel):
    """A closed public request object; dynamic maps use plain dict fields."""

    model_config = ConfigDict(extra="forbid")


class RecommendationChargerRequest(ClosedRequestModel):
    id: str
    connector_type: RecommendationConnectorTypeValue
    max_power_kw: PositiveFiniteFloat
    status: RecommendationChargerStatusValue

    def to_application_input(self) -> RecommendationChargerInput:
        return RecommendationChargerInput(
            id=self.id,
            connector_type=self.connector_type.value,
            max_power_kw=self.max_power_kw,
            status=self.status.value,
        )


class RecommendationStationRequest(ClosedRequestModel):
    id: str
    site_power_cap_kw: PositiveFiniteFloat
    chargers: list[RecommendationChargerRequest]

    def to_application_input(self) -> RecommendationStationInput:
        return RecommendationStationInput(
            id=self.id,
            site_power_cap_kw=self.site_power_cap_kw,
            chargers=tuple(charger.to_application_input() for charger in self.chargers),
        )


class CommittedPlanRequest(ClosedRequestModel):
    request_id: str
    station_id: str
    charger_id: str
    start_minute: NonNegativeStrictInt
    end_minute: NonNegativeStrictInt
    allocated_power_kw: PositiveFiniteFloat

    def to_application_input(self) -> CommittedPlanInput:
        return CommittedPlanInput(
            request_id=self.request_id,
            station_id=self.station_id,
            charger_id=self.charger_id,
            start_minute=self.start_minute,
            end_minute=self.end_minute,
            allocated_power_kw=self.allocated_power_kw,
        )


class RecommendationEVRequestRequest(ClosedRequestModel):
    id: str
    origin_id: str
    required_connector_type: RecommendationConnectorTypeValue
    required_energy_kwh: PositiveFiniteFloat
    max_charge_power_kw: PositiveFiniteFloat
    arrival_minute: NonNegativeStrictInt
    deadline_minute: NonNegativeStrictInt
    max_wait_minutes: NonNegativeStrictInt

    def to_application_input(self) -> RecommendationEVRequestInput:
        return RecommendationEVRequestInput(
            id=self.id,
            origin_id=self.origin_id,
            required_connector_type=self.required_connector_type.value,
            required_energy_kwh=self.required_energy_kwh,
            max_charge_power_kw=self.max_charge_power_kw,
            arrival_minute=self.arrival_minute,
            deadline_minute=self.deadline_minute,
            max_wait_minutes=self.max_wait_minutes,
        )


class NetworkSnapshotRequest(ClosedRequestModel):
    current_minute: NonNegativeStrictInt
    stations: list[RecommendationStationRequest]
    committed_plans: list[CommittedPlanRequest]

    def to_application_input(self) -> RecommendationSnapshotInput:
        return RecommendationSnapshotInput(
            current_minute=self.current_minute,
            stations=tuple(station.to_application_input() for station in self.stations),
            committed_plans=tuple(plan.to_application_input() for plan in self.committed_plans),
        )


class RecommendationRequest(ClosedRequestModel):
    network_snapshot: NetworkSnapshotRequest
    request: RecommendationEVRequestRequest
    travel_times: dict[str, dict[str, NonNegativeStrictInt]]
    policy: RecommendationBaselinePolicyValue
    k: PositiveStrictInt

    def to_application_input(self) -> RecommendationRequestInput:
        return RecommendationRequestInput(
            network_snapshot=self.network_snapshot.to_application_input(),
            request=self.request.to_application_input(),
            travel_times={origin: dict(minutes) for origin, minutes in self.travel_times.items()},
            policy=self.policy.value,
            k=self.k,
        )


class StationRecommendationResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    request_id: str
    station_id: str
    rank: int
    estimated_travel_minutes: int
    estimated_wait_minutes: int
    estimated_charge_minutes: int
    estimated_finish_minute: int
    is_feasible: bool
    reason_codes: tuple[RecommendationReasonCodeValue, ...]


class CandidateAllocationResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    request_id: str
    station_id: str
    charger_id: str
    start_minute: int
    end_minute: int
    allocated_power_kw: float


class RecommendationOptionResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    recommendation: StationRecommendationResponse
    candidate_allocation: CandidateAllocationResponse

    @classmethod
    def from_option(cls, option: RecommendationOption) -> "RecommendationOptionResponse":
        recommendation = option.recommendation
        candidate = option.candidate_plan
        return cls(
            recommendation=StationRecommendationResponse(
                request_id=recommendation.request_id,
                station_id=recommendation.station_id,
                rank=recommendation.rank,
                estimated_travel_minutes=recommendation.estimated_travel_minutes,
                estimated_wait_minutes=recommendation.estimated_wait_minutes,
                estimated_charge_minutes=recommendation.estimated_charge_minutes,
                estimated_finish_minute=recommendation.estimated_finish_minute,
                is_feasible=recommendation.is_feasible,
                reason_codes=tuple(RecommendationReasonCodeValue(code.value) for code in recommendation.reason_codes),
            ),
            candidate_allocation=CandidateAllocationResponse(
                request_id=candidate.request_id,
                station_id=candidate.station_id,
                charger_id=candidate.charger_id,
                start_minute=candidate.start_minute,
                end_minute=candidate.end_minute,
                allocated_power_kw=candidate.allocated_power_kw,
            ),
        )


class RecommendationsResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    options: tuple[RecommendationOptionResponse, ...]

    @classmethod
    def from_options(cls, options: tuple[RecommendationOption, ...]) -> "RecommendationsResponse":
        return cls(options=tuple(RecommendationOptionResponse.from_option(option) for option in options))
