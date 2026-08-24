"""Read-only deterministic candidate generation for M1.3."""

from decimal import ROUND_CEILING, Decimal

from src.verified_charging.domain import Charger, ChargerStatus, EVRequest, NetworkState, Station
from src.verified_charging.validation import CandidatePlan, validate_candidate_plan


def decision_minute(state: NetworkState, request: EVRequest) -> int:
    """Return the earliest minute at which this request can be considered."""
    return max(state.current_minute, request.arrival_minute)


def station_arrival_minute(state: NetworkState, request: EVRequest, travel_minutes: int) -> int:
    """Return the request's arrival time at one station."""
    return decision_minute(state, request) + travel_minutes


def allocated_power_kw(request: EVRequest, station: Station, charger: Charger) -> float:
    """Return the approved fixed candidate power without residual-power throttling."""
    return min(request.max_charge_power_kw, charger.max_power_kw, station.site_power_cap_kw)


def charge_minutes(request: EVRequest, power_kw: float) -> int:
    """Return the integer number of minutes required to represent full demand."""
    duration_minutes = Decimal(str(request.required_energy_kwh)) / Decimal(str(power_kw)) * Decimal(60)
    return int(duration_minutes.to_integral_value(rounding=ROUND_CEILING))


def candidate_start_minutes(state: NetworkState, station: Station, station_arrival: int) -> tuple[int, ...]:
    """Return the exact sorted event-based start set approved by M1.3 D09."""
    return tuple(
        sorted(
            {
                station_arrival,
                *(
                    plan.end_minute
                    for plan in state.committed_plans
                    if plan.station_id == station.id and plan.end_minute > station_arrival
                ),
            }
        )
    )


def find_best_candidate_for_station(
    state: NetworkState,
    request: EVRequest,
    station: Station,
    station_arrival: int,
) -> CandidatePlan | None:
    """Return the best feasible fixed-power candidate for one station, if any."""
    candidates: list[CandidatePlan] = []
    starts = candidate_start_minutes(state, station, station_arrival)

    for charger in sorted(station.chargers, key=lambda item: item.id):
        if charger.connector_type is not request.required_connector_type:
            continue
        if charger.status is not ChargerStatus.AVAILABLE:
            continue

        power_kw = allocated_power_kw(request, station, charger)
        duration_minutes = charge_minutes(request, power_kw)
        for start_minute in starts:
            end_minute = start_minute + duration_minutes
            if start_minute - station_arrival > request.max_wait_minutes:
                continue
            if end_minute > request.deadline_minute:
                continue

            candidate = CandidatePlan(
                request_id=request.id,
                station_id=station.id,
                charger_id=charger.id,
                start_minute=start_minute,
                end_minute=end_minute,
                allocated_power_kw=power_kw,
            )
            if validate_candidate_plan(state, candidate, request, station, charger).is_valid:
                candidates.append(candidate)

    if not candidates:
        return None
    return min(candidates, key=lambda candidate: (candidate.end_minute, candidate.start_minute, candidate.charger_id))
