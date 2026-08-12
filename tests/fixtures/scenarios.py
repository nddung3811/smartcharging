"""Seeded fixture factories shared by M1 domain and scenario tests."""

from dataclasses import dataclass
from random import Random

from src.domain import (
    Charger,
    ChargerFailureEvent,
    ChargerStatus,
    ConnectorType,
    EVRequest,
    NetworkState,
    ScenarioConfig,
    ScenarioKind,
    Station,
    TravelTimeMatrix,
)

DEFAULT_SEED = 42
DEFAULT_STATION_COUNT = 3
DEFAULT_CHARGERS_PER_STATION = 2
DEFAULT_REQUEST_COUNT = 6


@dataclass(frozen=True, slots=True)
class FixtureBundle:
    seed: int
    stations: tuple[Station, ...]
    workload: tuple[EVRequest, ...]
    initial_state: NetworkState
    scenario_config: ScenarioConfig


def make_charger(
    charger_id: str,
    connector_type: ConnectorType,
    max_power_kw: float = 50.0,
    status: ChargerStatus = ChargerStatus.AVAILABLE,
) -> Charger:
    return Charger(id=charger_id, connector_type=connector_type, max_power_kw=max_power_kw, status=status)


def make_network(
    *,
    seed: int = DEFAULT_SEED,
    station_count: int = DEFAULT_STATION_COUNT,
    chargers_per_station: int = DEFAULT_CHARGERS_PER_STATION,
    charger_max_power_kw: float = 50.0,
    site_power_cap_kw: float | None = None,
) -> tuple[Station, ...]:
    if station_count < 1:
        raise ValueError("station_count must be at least 1")
    if chargers_per_station < 1:
        raise ValueError("chargers_per_station must be at least 1")
    rng = Random(seed)
    connectors = tuple(ConnectorType)
    stations: list[Station] = []
    for station_number in range(1, station_count + 1):
        chargers = [
            make_charger(
                f"charger-{station_number:03d}-{charger_number:02d}",
                connectors[rng.randrange(len(connectors))],
                charger_max_power_kw,
            )
            for charger_number in range(1, chargers_per_station + 1)
        ]
        stations.append(
            Station(
                id=f"station-{station_number:03d}",
                site_power_cap_kw=(
                    site_power_cap_kw if site_power_cap_kw is not None else charger_max_power_kw * chargers_per_station
                ),
                chargers=chargers,
            )
        )
    return tuple(stations)


def make_travel_time_matrix(
    *,
    seed: int = DEFAULT_SEED,
    origin_count: int = DEFAULT_STATION_COUNT,
    stations: tuple[Station, ...],
    min_travel_minutes: int = 5,
    max_travel_minutes: int = 30,
) -> TravelTimeMatrix:
    if origin_count < 1:
        raise ValueError("origin_count must be at least 1")
    if min_travel_minutes < 0 or max_travel_minutes < min_travel_minutes:
        raise ValueError("travel minute bounds are invalid")
    rng = Random(seed)
    return TravelTimeMatrix(
        {
            f"origin-{origin_number:03d}": {
                station.id: rng.randint(min_travel_minutes, max_travel_minutes) for station in stations
            }
            for origin_number in range(1, origin_count + 1)
        }
    )


def make_workload(
    *,
    seed: int = DEFAULT_SEED,
    request_count: int = DEFAULT_REQUEST_COUNT,
    origin_count: int = DEFAULT_STATION_COUNT,
    required_energy_kwh_min: float = 10.0,
    required_energy_kwh_max: float = 40.0,
    max_charge_power_kw: float = 50.0,
    arrival_minute_max: int = 60,
    max_wait_minutes: int = 30,
) -> tuple[EVRequest, ...]:
    if request_count < 0:
        raise ValueError("request_count must not be negative")
    if origin_count < 1:
        raise ValueError("origin_count must be at least 1")
    if required_energy_kwh_min <= 0 or required_energy_kwh_max < required_energy_kwh_min:
        raise ValueError("energy bounds are invalid")
    if arrival_minute_max < 0 or max_wait_minutes < 0:
        raise ValueError("workload minute bounds are invalid")
    rng = Random(seed)
    connectors = tuple(ConnectorType)
    workload: list[EVRequest] = []
    for request_number in range(1, request_count + 1):
        arrival_minute = rng.randint(0, arrival_minute_max)
        workload.append(
            EVRequest(
                id=f"request-{request_number:03d}",
                origin_id=f"origin-{rng.randint(1, origin_count):03d}",
                required_connector_type=connectors[rng.randrange(len(connectors))],
                required_energy_kwh=round(rng.uniform(required_energy_kwh_min, required_energy_kwh_max), 2),
                max_charge_power_kw=max_charge_power_kw,
                arrival_minute=arrival_minute,
                deadline_minute=arrival_minute + max_wait_minutes + 120,
                max_wait_minutes=max_wait_minutes,
            )
        )
    return tuple(workload)


def make_network_state(
    stations: tuple[Station, ...],
    *,
    current_minute: int = 0,
    active_requests: tuple[EVRequest, ...] = (),
    queued_requests: tuple[EVRequest, ...] = (),
) -> NetworkState:
    return NetworkState(
        stations={station.id: station for station in stations},
        current_minute=current_minute,
        active_requests=list(active_requests),
        queued_requests=list(queued_requests),
    )


def make_charger_failure_event(station_id: str, charger_id: str, *, occurred_minute: int = 30) -> ChargerFailureEvent:
    return ChargerFailureEvent(station_id=station_id, charger_id=charger_id, occurred_minute=occurred_minute)


def make_scenario_config(
    *,
    kind: ScenarioKind,
    seed: int,
    stations: tuple[Station, ...],
    travel_time_matrix: TravelTimeMatrix,
    workload: tuple[EVRequest, ...],
    charger_failure_events: tuple[ChargerFailureEvent, ...] = (),
) -> ScenarioConfig:
    return ScenarioConfig(
        kind=kind,
        seed=seed,
        stations=stations,
        travel_time_matrix=travel_time_matrix,
        workload=workload,
        charger_failure_events=charger_failure_events,
    )


def make_fixture_bundle(
    *,
    seed: int = DEFAULT_SEED,
    station_count: int = DEFAULT_STATION_COUNT,
    chargers_per_station: int = DEFAULT_CHARGERS_PER_STATION,
    request_count: int = DEFAULT_REQUEST_COUNT,
    origin_count: int | None = None,
    kind: ScenarioKind = ScenarioKind.NORMAL_DEMAND,
    charger_failure_events: tuple[ChargerFailureEvent, ...] = (),
) -> FixtureBundle:
    effective_origin_count = origin_count if origin_count is not None else station_count
    stations = make_network(seed=seed, station_count=station_count, chargers_per_station=chargers_per_station)
    travel_time_matrix = make_travel_time_matrix(seed=seed, origin_count=effective_origin_count, stations=stations)
    workload = make_workload(seed=seed, request_count=request_count, origin_count=effective_origin_count)
    scenario_config = make_scenario_config(
        kind=kind,
        seed=seed,
        stations=stations,
        travel_time_matrix=travel_time_matrix,
        workload=workload,
        charger_failure_events=charger_failure_events,
    )
    return FixtureBundle(
        seed=seed,
        stations=stations,
        workload=workload,
        initial_state=make_network_state(stations),
        scenario_config=scenario_config,
    )


def make_normal_demand_bundle(*, seed: int = DEFAULT_SEED) -> FixtureBundle:
    return make_fixture_bundle(seed=seed)


def make_uneven_demand_bundle(*, seed: int = DEFAULT_SEED) -> FixtureBundle:
    bundle = make_fixture_bundle(seed=seed, kind=ScenarioKind.UNEVEN_DEMAND)
    workload = tuple(
        EVRequest(
            id=request.id,
            origin_id="origin-001",
            required_connector_type=request.required_connector_type,
            required_energy_kwh=request.required_energy_kwh,
            max_charge_power_kw=request.max_charge_power_kw,
            arrival_minute=request.arrival_minute,
            deadline_minute=request.deadline_minute,
            max_wait_minutes=request.max_wait_minutes,
        )
        for request in bundle.workload
    )
    config = make_scenario_config(
        kind=ScenarioKind.UNEVEN_DEMAND,
        seed=seed,
        stations=bundle.stations,
        travel_time_matrix=bundle.scenario_config.travel_time_matrix,
        workload=workload,
    )
    return FixtureBundle(
        seed=seed,
        stations=bundle.stations,
        workload=workload,
        initial_state=bundle.initial_state,
        scenario_config=config,
    )


def make_charger_failure_bundle(*, seed: int = DEFAULT_SEED) -> FixtureBundle:
    bundle = make_fixture_bundle(seed=seed)
    station = bundle.stations[0]
    event = make_charger_failure_event(station.id, station.chargers[0].id)
    route_minutes = {
        origin_id: dict(minutes)
        for origin_id, minutes in bundle.scenario_config.travel_time_matrix.minutes_by_origin.items()
    }
    for origin_station in bundle.stations:
        route_minutes[origin_station.id] = {
            destination_station.id: 0 if destination_station.id == origin_station.id else 10
            for destination_station in bundle.stations
        }
    travel_times = TravelTimeMatrix(route_minutes)
    config = make_scenario_config(
        kind=ScenarioKind.CHARGER_FAILURE,
        seed=seed,
        stations=bundle.stations,
        travel_time_matrix=travel_times,
        workload=bundle.workload,
        charger_failure_events=(event,),
    )
    return FixtureBundle(
        seed=seed,
        stations=bundle.stations,
        workload=bundle.workload,
        initial_state=bundle.initial_state,
        scenario_config=config,
    )
