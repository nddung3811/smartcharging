"""Whole-request validation and deterministic M3.3.1 station selection."""

from __future__ import annotations

import math

from src.network_offers.contracts import (
    EligibleStation,
    InitialNetworkRequest,
    NetworkOfferInputError,
    NetworkPolicy,
    NetworkSnapshotInput,
)


def validate_and_select_stations(
    snapshot: NetworkSnapshotInput,
    request: InitialNetworkRequest,
) -> tuple[EligibleStation, ...]:
    """Validate the whole operation before returning station work in stable order."""
    _validate_scalar_input(snapshot, request)
    station_ids = [state.station.id for state in snapshot.stations]
    if len(station_ids) != len(set(station_ids)):
        raise NetworkOfferInputError("station IDs must be unique")
    station_by_id = {state.station.id: state for state in snapshot.stations}
    for state in snapshot.stations:
        try:
            state.validate()
        except ValueError as error:
            raise NetworkOfferInputError("invalid station runtime state") from error
        if state.current_minute != snapshot.current_minute:
            raise NetworkOfferInputError("station current_minute must match network snapshot")
    active_ids = [session.request_id for state in snapshot.stations for session in state.sessions]
    if len(active_ids) != len(set(active_ids)):
        raise NetworkOfferInputError("active request IDs must be unique network-wide")
    if request.request_id in active_ids:
        raise NetworkOfferInputError("initial request ID must be absent network-wide")

    if request.allowed_station_ids is None:
        evaluated_ids = set(station_by_id)
    else:
        if not request.allowed_station_ids:
            raise NetworkOfferInputError("allowed_station_ids must not be empty")
        if len(request.allowed_station_ids) != len(set(request.allowed_station_ids)):
            raise NetworkOfferInputError("allowed_station_ids must be unique")
        unknown = set(request.allowed_station_ids) - set(station_by_id)
        if unknown:
            raise NetworkOfferInputError("allowed_station_ids contains an unknown station")
        evaluated_ids = set(request.allowed_station_ids)

    preferred = request.preferred_station_id
    if preferred is not None and preferred not in station_by_id:
        raise NetworkOfferInputError("preferred station must exist")
    if request.policy is NetworkPolicy.PREFERRED_STATION:
        if preferred is None:
            raise NetworkOfferInputError("PREFERRED_STATION requires preferred_station_id")
        if preferred not in evaluated_ids:
            raise NetworkOfferInputError("preferred station must be evaluated")

    travel_ids = [item.station_id for item in request.travel_times]
    if len(travel_ids) != len(set(travel_ids)):
        raise NetworkOfferInputError("travel station IDs must be unique")
    if set(travel_ids) - set(station_by_id):
        raise NetworkOfferInputError("travel data contains an unknown station")
    travel_by_id = {item.station_id: item.travel_minutes for item in request.travel_times}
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
            request.request_minute + int(travel_by_id[station_id]),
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
