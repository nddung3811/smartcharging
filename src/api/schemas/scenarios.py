"""Strict public DTOs and explicit field-by-field M2.2 scenario mappings."""

from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StrictFloat, StrictInt

from src.application.scenario_inputs import (
    ChargerFailureEventInput,
    ChargerInput,
    EVRequestInput,
    ScenarioCompareInput,
    ScenarioInput,
    ScenarioRunInput,
    StationInput,
)
from src.evaluation import ScenarioResult


class ScenarioKindValue(StrEnum):
    NORMAL_DEMAND = "NORMAL_DEMAND"
    UNEVEN_DEMAND = "UNEVEN_DEMAND"
    CHARGER_FAILURE = "CHARGER_FAILURE"


class BaselinePolicyValue(StrEnum):
    NEAREST_STATION = "NEAREST_STATION"
    LEAST_LOADED = "LEAST_LOADED"
    EARLIEST_COMPLETION = "EARLIEST_COMPLETION"


class ConnectorTypeValue(StrEnum):
    CCS2 = "CCS2"
    CHADEMO = "CHADEMO"


class ChargerStatusValue(StrEnum):
    AVAILABLE = "AVAILABLE"
    FAULTED = "FAULTED"


class RequestFinalStatusValue(StrEnum):
    SERVED = "SERVED"
    REJECTED = "REJECTED"
    UNSERVED = "UNSERVED"


PositiveFiniteFloat = Annotated[StrictFloat, Field(gt=0, allow_inf_nan=False)]
NonNegativeStrictInt = Annotated[StrictInt, Field(ge=0)]
PositiveStrictInt = Annotated[StrictInt, Field(ge=1)]
Probability = Annotated[StrictFloat, Field(ge=0, le=1, allow_inf_nan=False)]


class StrictRequestModel(BaseModel):
    """Request DTO policy shared only by M2.2 scenario schemas."""

    model_config = ConfigDict(extra="forbid")


class ChargerRequest(StrictRequestModel):
    id: str
    connector_type: ConnectorTypeValue
    max_power_kw: PositiveFiniteFloat
    status: ChargerStatusValue

    def to_application_input(self) -> ChargerInput:
        return ChargerInput(
            id=self.id,
            connector_type=self.connector_type.value,
            max_power_kw=self.max_power_kw,
            status=self.status.value,
        )


class StationRequest(StrictRequestModel):
    id: str
    site_power_cap_kw: PositiveFiniteFloat
    chargers: list[ChargerRequest]

    def to_application_input(self) -> StationInput:
        return StationInput(
            id=self.id,
            site_power_cap_kw=self.site_power_cap_kw,
            chargers=tuple(charger.to_application_input() for charger in self.chargers),
        )


class EVRequestRequest(StrictRequestModel):
    id: str
    origin_id: str
    required_connector_type: ConnectorTypeValue
    required_energy_kwh: PositiveFiniteFloat
    max_charge_power_kw: PositiveFiniteFloat
    arrival_minute: NonNegativeStrictInt
    deadline_minute: NonNegativeStrictInt
    max_wait_minutes: NonNegativeStrictInt

    def to_application_input(self) -> EVRequestInput:
        return EVRequestInput(
            id=self.id,
            origin_id=self.origin_id,
            required_connector_type=self.required_connector_type.value,
            required_energy_kwh=self.required_energy_kwh,
            max_charge_power_kw=self.max_charge_power_kw,
            arrival_minute=self.arrival_minute,
            deadline_minute=self.deadline_minute,
            max_wait_minutes=self.max_wait_minutes,
        )


class ChargerFailureEventRequest(StrictRequestModel):
    station_id: str
    charger_id: str
    occurred_minute: NonNegativeStrictInt

    def to_application_input(self) -> ChargerFailureEventInput:
        return ChargerFailureEventInput(
            station_id=self.station_id,
            charger_id=self.charger_id,
            occurred_minute=self.occurred_minute,
        )


class ScenarioRequest(StrictRequestModel):
    kind: ScenarioKindValue
    seed: StrictInt
    stations: list[StationRequest]
    travel_times: dict[str, dict[str, NonNegativeStrictInt]]
    workload: list[EVRequestRequest]
    charger_failure_events: list[ChargerFailureEventRequest]

    def to_application_input(self) -> ScenarioInput:
        return ScenarioInput(
            kind=self.kind.value,
            seed=self.seed,
            stations=tuple(station.to_application_input() for station in self.stations),
            travel_times={origin: dict(minutes) for origin, minutes in self.travel_times.items()},
            workload=tuple(request.to_application_input() for request in self.workload),
            charger_failure_events=tuple(event.to_application_input() for event in self.charger_failure_events),
        )


class ScenarioRunRequest(StrictRequestModel):
    scenario: ScenarioRequest
    policy: BaselinePolicyValue
    k: PositiveStrictInt
    acceptance_probability: Probability

    def to_application_input(self) -> ScenarioRunInput:
        return ScenarioRunInput(
            scenario=self.scenario.to_application_input(),
            policy=self.policy.value,
            k=self.k,
            acceptance_probability=self.acceptance_probability,
        )


class ScenarioCompareRequest(StrictRequestModel):
    scenario: ScenarioRequest
    k: PositiveStrictInt
    acceptance_probability: Probability

    def to_application_input(self) -> ScenarioCompareInput:
        return ScenarioCompareInput(
            scenario=self.scenario.to_application_input(),
            k=self.k,
            acceptance_probability=self.acceptance_probability,
        )


class AcceptedPlanResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    request_id: str
    station_id: str
    charger_id: str
    start_minute: int
    end_minute: int
    allocated_power_kw: float


class RequestOutcomeResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    request_id: str
    final_status: RequestFinalStatusValue
    total_wait_minutes: int
    replan_count: int
    plan_history: tuple[AcceptedPlanResponse, ...]


class ScenarioMetricsResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    average_wait_minutes: float
    unserved_rejected_rate: float
    hard_constraint_violations: int


class ScenarioResultResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    scenario_kind: ScenarioKindValue
    policy: BaselinePolicyValue
    seed: int
    k: int
    acceptance_probability: float
    outcomes: tuple[RequestOutcomeResponse, ...]
    metrics: ScenarioMetricsResponse

    @classmethod
    def from_result(cls, result: ScenarioResult) -> "ScenarioResultResponse":
        return cls(
            scenario_kind=ScenarioKindValue(result.scenario_kind.value),
            policy=BaselinePolicyValue(result.policy.value),
            seed=result.seed,
            k=result.k,
            acceptance_probability=result.acceptance_probability,
            outcomes=tuple(
                RequestOutcomeResponse(
                    request_id=outcome.request_id,
                    final_status=RequestFinalStatusValue(outcome.final_status.value),
                    total_wait_minutes=outcome.total_wait_minutes,
                    replan_count=outcome.replan_count,
                    plan_history=tuple(
                        AcceptedPlanResponse(
                            request_id=plan.request_id,
                            station_id=plan.station_id,
                            charger_id=plan.charger_id,
                            start_minute=plan.start_minute,
                            end_minute=plan.end_minute,
                            allocated_power_kw=plan.allocated_power_kw,
                        )
                        for plan in outcome.plan_history
                    ),
                )
                for outcome in result.outcomes
            ),
            metrics=ScenarioMetricsResponse(
                average_wait_minutes=result.metrics.average_wait_minutes,
                unserved_rejected_rate=result.metrics.unserved_rejected_rate,
                hard_constraint_violations=result.metrics.hard_constraint_violations,
            ),
        )


class ScenarioCompareResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    results: tuple[ScenarioResultResponse, ...]
