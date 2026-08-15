"""Pure-Python M2.3 application service for M1 recommendations."""

from src.application.errors import ApplicationInputError, ApplicationInvariantError
from src.application.recommendation_inputs import (
    CommittedPlanInput,
    RecommendationChargerInput,
    RecommendationEVRequestInput,
    RecommendationRequestInput,
    RecommendationSnapshotInput,
    RecommendationStationInput,
)
from src.domain import (
    AcceptedPlan,
    Charger,
    ChargerStatus,
    ConnectorType,
    EVRequest,
    NetworkState,
    Station,
    TravelTimeMatrix,
)
from src.recommendation import BaselinePolicy, RecommendationOption, recommend_top_k


def recommend_from_input(recommendation_input: RecommendationRequestInput) -> tuple[RecommendationOption, ...]:
    """Construct M1 inputs, then return M1's exact immutable Top-K result."""

    state, request, travel_times, policy = _construct_recommendation_inputs(recommendation_input)
    try:
        return recommend_top_k(state, request, travel_times, policy, recommendation_input.k)
    except ValueError as error:
        raise ApplicationInputError("recommendation input is invalid") from error
    except RuntimeError as error:
        raise ApplicationInvariantError("recommendation invariant failed") from error


def _construct_recommendation_inputs(
    recommendation_input: RecommendationRequestInput,
) -> tuple[NetworkState, EVRequest, TravelTimeMatrix, BaselinePolicy]:
    try:
        state = _construct_network_state(recommendation_input.network_snapshot)
        request = _construct_request(recommendation_input.request)
        travel_times = TravelTimeMatrix(recommendation_input.travel_times)
        policy = BaselinePolicy(recommendation_input.policy)
    except ValueError as error:
        raise ApplicationInputError("recommendation input is invalid") from error
    return state, request, travel_times, policy


def _construct_network_state(snapshot: RecommendationSnapshotInput) -> NetworkState:
    _validate_station_ids(snapshot.stations)
    stations = tuple(_construct_station(item) for item in snapshot.stations)
    stations_by_id = {station.id: station for station in stations}
    _validate_committed_plans(snapshot.committed_plans, stations_by_id)
    committed_plans = [_construct_committed_plan(item) for item in snapshot.committed_plans]
    return NetworkState(
        stations=stations_by_id,
        current_minute=snapshot.current_minute,
        active_requests=[],
        queued_requests=[],
        committed_plans=committed_plans,
    )


def _validate_station_ids(stations: tuple[RecommendationStationInput, ...]) -> None:
    station_ids = [station.id for station in stations]
    if len(station_ids) != len(set(station_ids)):
        raise ValueError("snapshot station ids must be unique")


def _validate_committed_plans(
    committed_plans: tuple[CommittedPlanInput, ...], stations_by_id: dict[str, Station]
) -> None:
    seen_plan_values: set[tuple[str, str, str, int, int, float]] = set()
    seen_request_ids: set[str] = set()

    for plan in committed_plans:
        plan_values = (
            plan.request_id,
            plan.station_id,
            plan.charger_id,
            plan.start_minute,
            plan.end_minute,
            plan.allocated_power_kw,
        )
        if plan_values in seen_plan_values:
            raise ValueError("snapshot committed plans must not contain an exact duplicate")
        seen_plan_values.add(plan_values)

        if plan.request_id in seen_request_ids:
            raise ValueError("snapshot committed plan request ids must be unique")
        seen_request_ids.add(plan.request_id)

        station = stations_by_id.get(plan.station_id)
        if station is None:
            raise ValueError("snapshot committed plan station must exist")
        if not any(charger.id == plan.charger_id for charger in station.chargers):
            raise ValueError("snapshot committed plan charger must exist at its station")


def _construct_station(station_input: RecommendationStationInput) -> Station:
    return Station(
        id=station_input.id,
        site_power_cap_kw=station_input.site_power_cap_kw,
        chargers=[_construct_charger(item) for item in station_input.chargers],
    )


def _construct_charger(charger_input: RecommendationChargerInput) -> Charger:
    return Charger(
        id=charger_input.id,
        connector_type=ConnectorType(charger_input.connector_type),
        max_power_kw=charger_input.max_power_kw,
        status=ChargerStatus(charger_input.status),
    )


def _construct_committed_plan(plan_input: CommittedPlanInput) -> AcceptedPlan:
    return AcceptedPlan(
        request_id=plan_input.request_id,
        station_id=plan_input.station_id,
        charger_id=plan_input.charger_id,
        start_minute=plan_input.start_minute,
        end_minute=plan_input.end_minute,
        allocated_power_kw=plan_input.allocated_power_kw,
    )


def _construct_request(request_input: RecommendationEVRequestInput) -> EVRequest:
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
