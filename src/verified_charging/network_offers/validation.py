"""Whole-request validation and deterministic M3.3.1 station selection."""

from __future__ import annotations

import math

from src.verified_charging.network_offers.contracts import (
    EligibleStation,
    InitialNetworkRequest,
    NetworkOfferInputError,
    NetworkPolicy,
    NetworkSnapshotInput,
    RerouteNetworkRequest,
    StationTravelTime,
)
from src.verified_charging.runtime.models import RuntimeSession, ServiceStatus, StationRuntimeState


def validate_and_select_stations(
    snapshot: NetworkSnapshotInput,
    request: InitialNetworkRequest,
) -> tuple[EligibleStation, ...]:
    """Validate the whole operation before returning station work in stable order."""
    _validate_scalar_input(snapshot, request)
    station_by_id = _validate_snapshot(snapshot)
    active_ids = _active_request_ids(snapshot)
    _validate_unique_active_request_ids(active_ids)
    if request.request_id in active_ids:
        raise NetworkOfferInputError("initial request ID must be absent network-wide")
    return _select_stations(
        station_by_id,
        request.request_minute,
        request.allowed_station_ids,
        request.preferred_station_id,
        request.policy,
        request.travel_times,
    )


def validate_and_prepare_reroute(
    snapshot: NetworkSnapshotInput,
    request: RerouteNetworkRequest,
) -> tuple[InitialNetworkRequest, tuple[EligibleStation, ...]]:
    """Validate reroute identity and derive an authoritative evaluation request."""
    if not request.request_id or not request.source_station_id:
        raise NetworkOfferInputError("reroute identity fields must not be empty")
    station_by_id = _validate_snapshot(snapshot)
    active_ids = _active_request_ids(snapshot)
    _validate_unique_active_request_ids(active_ids)
    matches = tuple(
        (state.station.id, session)
        for state in snapshot.stations
        for session in state.sessions
        if session.request_id == request.request_id
    )
    if len(matches) != 1:
        raise NetworkOfferInputError("reroute request ID must exist exactly once")
    actual_station_id, source_session = matches[0]
    if actual_station_id != request.source_station_id:
        raise NetworkOfferInputError("reroute request must exist at source_station_id")
    if source_session.service_status is not ServiceStatus.DISRUPTED:
        raise NetworkOfferInputError("reroute source session must be DISRUPTED")

    evaluation_request = _authoritative_reroute_request(snapshot, request, source_session)
    _validate_scalar_input(snapshot, evaluation_request)
    eligible = _select_stations(
        station_by_id,
        snapshot.current_minute,
        request.allowed_station_ids,
        request.preferred_station_id,
        request.policy,
        request.travel_times,
        excluded_station_id=request.source_station_id,
    )
    return evaluation_request, eligible


def _validate_snapshot(snapshot: NetworkSnapshotInput) -> dict[str, StationRuntimeState]:
    if snapshot.current_minute < 0:
        raise NetworkOfferInputError("network current_minute must not be negative")
    station_ids = [state.station.id for state in snapshot.stations]
    if len(station_ids) != len(set(station_ids)):
        raise NetworkOfferInputError("station IDs must be unique")
    for state in snapshot.stations:
        try:
            state.validate()
        except ValueError as error:
            raise NetworkOfferInputError("invalid station runtime state") from error
        if state.current_minute != snapshot.current_minute:
            raise NetworkOfferInputError("station current_minute must match network snapshot")
    return {state.station.id: state for state in snapshot.stations}


def _active_request_ids(snapshot: NetworkSnapshotInput) -> list[str]:
    return [session.request_id for state in snapshot.stations for session in state.sessions]


def _validate_unique_active_request_ids(active_ids: list[str]) -> None:
    if len(active_ids) != len(set(active_ids)):
        raise NetworkOfferInputError("active request IDs must be unique network-wide")


def _authoritative_reroute_request(
    snapshot: NetworkSnapshotInput,
    request: RerouteNetworkRequest,
    source_session: RuntimeSession,
) -> InitialNetworkRequest:
    return InitialNetworkRequest(
        request_id=source_session.request_id,
        request_minute=snapshot.current_minute,
        origin_id=source_session.station_id,
        connector_type=source_session.connector_type,
        required_energy_kwh=source_session.remaining_energy_kwh,
        max_power_kw=source_session.max_power_kw,
        energy_deadline_minute=source_session.energy_deadline_minute,
        allowed_station_ids=request.allowed_station_ids,
        preferred_station_id=request.preferred_station_id,
        policy=request.policy,
        travel_times=request.travel_times,
        per_station_solve_limit_seconds=request.per_station_solve_limit_seconds,
    )


def _select_stations(
    station_by_id: dict[str, StationRuntimeState],
    request_minute: int,
    allowed_station_ids: tuple[str, ...] | None,
    preferred_station_id: str | None,
    policy: NetworkPolicy,
    travel_times: tuple[StationTravelTime, ...],
    *,
    excluded_station_id: str | None = None,
) -> tuple[EligibleStation, ...]:
    if allowed_station_ids is None:
        evaluated_ids = set(station_by_id)
    else:
        if not allowed_station_ids:
            raise NetworkOfferInputError("allowed_station_ids must not be empty")
        if len(allowed_station_ids) != len(set(allowed_station_ids)):
            raise NetworkOfferInputError("allowed_station_ids must be unique")
        unknown = set(allowed_station_ids) - set(station_by_id)
        if unknown:
            raise NetworkOfferInputError("allowed_station_ids contains an unknown station")
        evaluated_ids = set(allowed_station_ids)
    if excluded_station_id is not None:
        evaluated_ids.discard(excluded_station_id)

    preferred = preferred_station_id
    if preferred is not None and preferred not in station_by_id:
        raise NetworkOfferInputError("preferred station must exist")
    if policy is NetworkPolicy.PREFERRED_STATION:
        if preferred is None:
            raise NetworkOfferInputError("PREFERRED_STATION requires preferred_station_id")
        if preferred not in evaluated_ids:
            raise NetworkOfferInputError("preferred station must be evaluated")

    travel_ids = [item.station_id for item in travel_times]
    if len(travel_ids) != len(set(travel_ids)):
        raise NetworkOfferInputError("travel station IDs must be unique")
    if set(travel_ids) - set(station_by_id):
        raise NetworkOfferInputError("travel data contains an unknown station")
    travel_by_id = {item.station_id: item.travel_minutes for item in travel_times}
    if evaluated_ids - set(travel_by_id):
        raise NetworkOfferInputError("travel data must cover every evaluated station")
    evaluated_travel = (travel_by_id[station_id] for station_id in evaluated_ids)
    if any(not _is_whole_minutes(value) for value in evaluated_travel):
        raise NetworkOfferInputError("travel minutes must be finite whole minutes")
    if any(travel_by_id[station_id] < 0 for station_id in evaluated_ids):
        raise NetworkOfferInputError("travel minutes must not be negative")

    return tuple(
        EligibleStation(
            station_by_id[station_id],
            int(travel_by_id[station_id]),
            request_minute + int(travel_by_id[station_id]),
        )
        for station_id in sorted(evaluated_ids)
    )


def _is_whole_minutes(value: float) -> bool:
    """Travel lives in the repository-wide integer-minute domain (D04)."""
    return math.isfinite(value) and float(value).is_integer()


def _validate_scalar_input(snapshot: NetworkSnapshotInput, request: InitialNetworkRequest) -> None:
    if snapshot.current_minute < 0 or request.request_minute != snapshot.current_minute:
        raise NetworkOfferInputError("request and snapshot current_minute must be coherent")
    if not request.request_id or not request.origin_id:
        raise NetworkOfferInputError("request identity fields must not be empty")
    if request.required_energy_kwh <= 0 or request.max_power_kw <= 0:
        raise NetworkOfferInputError("candidate energy and power must be positive")
    if not math.isfinite(request.required_energy_kwh) or not math.isfinite(request.max_power_kw):
        raise NetworkOfferInputError("candidate energy and power must be finite")
    if request.energy_deadline_minute <= request.request_minute:
        raise NetworkOfferInputError("candidate deadline must follow request minute")
    if not math.isfinite(request.per_station_solve_limit_seconds) or request.per_station_solve_limit_seconds <= 0:
        raise NetworkOfferInputError("per-station solve limit must be finite and positive")
    capabilities = request.connector_capabilities
    if capabilities:
        connector_types = [item.connector_type for item in capabilities]
        if len(connector_types) != len(set(connector_types)):
            raise NetworkOfferInputError("connector capability types must be unique")
        if any(
            isinstance(item.max_power_kw, bool)
            or not isinstance(item.max_power_kw, int | float)
            or not math.isfinite(item.max_power_kw)
            or item.max_power_kw <= 0
            for item in capabilities
        ):
            raise NetworkOfferInputError("connector capability power must be finite and positive")
