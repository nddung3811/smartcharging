"""Pure-Python M2.2 application services for M1 scenario execution."""

from src.application.errors import ApplicationInputError, ApplicationInvariantError
from src.application.scenario_inputs import (
    ChargerFailureEventInput,
    ChargerInput,
    EVRequestInput,
    ScenarioCompareInput,
    ScenarioInput,
    ScenarioRunInput,
    StationInput,
)
from src.domain import (
    Charger,
    ChargerFailureEvent,
    ChargerStatus,
    ConnectorType,
    EVRequest,
    ScenarioConfig,
    ScenarioKind,
    Station,
    TravelTimeMatrix,
)
from src.evaluation import ScenarioResult
from src.recommendation import BaselinePolicy
from src.simulation import run_all_baselines, run_scenario


def run_scenario_from_input(scenario_input: ScenarioRunInput) -> ScenarioResult:
    """Construct M1 inputs and run one approved baseline scenario."""

    config = _construct_scenario_config(scenario_input.scenario)
    try:
        return run_scenario(
            config,
            BaselinePolicy(scenario_input.policy),
            scenario_input.k,
            scenario_input.acceptance_probability,
        )
    except ValueError as error:
        raise ApplicationInputError("scenario input is invalid") from error
    except RuntimeError as error:
        raise ApplicationInvariantError("scenario orchestration failed") from error


def run_all_baselines_from_input(scenario_input: ScenarioCompareInput) -> tuple[ScenarioResult, ...]:
    """Construct M1 inputs and run all baselines in M1 canonical order."""

    config = _construct_scenario_config(scenario_input.scenario)
    try:
        return run_all_baselines(config, scenario_input.k, scenario_input.acceptance_probability)
    except ValueError as error:
        raise ApplicationInputError("scenario input is invalid") from error
    except RuntimeError as error:
        raise ApplicationInvariantError("scenario orchestration failed") from error


def _construct_scenario_config(scenario_input: ScenarioInput) -> ScenarioConfig:
    try:
        return ScenarioConfig(
            kind=ScenarioKind(scenario_input.kind),
            seed=scenario_input.seed,
            stations=tuple(_construct_station(item) for item in scenario_input.stations),
            travel_time_matrix=TravelTimeMatrix(scenario_input.travel_times),
            workload=tuple(_construct_request(item) for item in scenario_input.workload),
            charger_failure_events=tuple(
                _construct_failure_event(item) for item in scenario_input.charger_failure_events
            ),
        )
    except ValueError as error:
        raise ApplicationInputError("scenario input is invalid") from error


def _construct_station(station_input: StationInput) -> Station:
    return Station(
        id=station_input.id,
        site_power_cap_kw=station_input.site_power_cap_kw,
        chargers=[_construct_charger(item) for item in station_input.chargers],
    )


def _construct_charger(charger_input: ChargerInput) -> Charger:
    return Charger(
        id=charger_input.id,
        connector_type=ConnectorType(charger_input.connector_type),
        max_power_kw=charger_input.max_power_kw,
        status=ChargerStatus(charger_input.status),
    )


def _construct_request(request_input: EVRequestInput) -> EVRequest:
    return EVRequest(
        id=request_input.id,
        origin_id=request_input.origin_id,
        required_connector_type=ConnectorType(request_input.required_connector_type),
        required_energy_kwh=request_input.required_energy_kwh,
        max_charge_power_kw=request_input.max_charge_power_kw,
        arrival_minute=request_input.arrival_minute,
        deadline_minute=request_input.deadline_minute,
        max_wait_minutes=request_input.max_wait_minutes,
    )


def _construct_failure_event(event_input: ChargerFailureEventInput) -> ChargerFailureEvent:
    return ChargerFailureEvent(
        station_id=event_input.station_id,
        charger_id=event_input.charger_id,
        occurred_minute=event_input.occurred_minute,
    )
