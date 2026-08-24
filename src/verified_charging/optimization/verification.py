"""Independent deterministic verifier for normalized M3.1 outputs."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping

from src.verified_charging.domain.charging import Charger, ChargerStatus
from src.verified_charging.optimization.contracts import (
    ENERGY_TOLERANCE_KWH,
    POWER_TOLERANCE_KW,
    CandidateRequest,
    ChargingSlice,
    FlexibleSession,
    SessionAssignment,
    SessionPhase,
    StationOptimizationInput,
)
from src.verified_charging.optimization.time_grid import canonical_breakpoints, canonical_segments


def verify_publishable_result(
    optimization_input: StationOptimizationInput,
    assignments: tuple[SessionAssignment, ...],
    slices: tuple[ChargingSlice, ...],
    *,
    candidate_served: bool,
) -> tuple[bool, str | None]:
    """Check normalized allocations without relying on the solver model."""
    try:
        _verify(optimization_input, assignments, slices, candidate_served)
    except ValueError as error:
        return False, str(error)
    return True, None


def _verify(
    optimization_input: StationOptimizationInput,
    assignments: tuple[SessionAssignment, ...],
    slices: tuple[ChargingSlice, ...],
    candidate_served: bool,
) -> None:
    station = optimization_input.station
    charger_by_id = {charger.id: charger for charger in station.chargers}
    sessions: dict[str, FlexibleSession] = {
        session.request_id: session for session in optimization_input.existing_sessions
    }
    candidate = optimization_input.candidate_request
    if candidate is not None:
        sessions[candidate.request_id] = _candidate_session(candidate)
    breakpoints = set(canonical_breakpoints(optimization_input))
    segments = {(segment.start_minute, segment.end_minute) for segment in canonical_segments(optimization_input)}
    assignment_by_request = {assignment.request_id: assignment for assignment in assignments}
    if len(assignment_by_request) != len(assignments):
        raise ValueError("duplicate session assignment")
    for session in optimization_input.existing_sessions:
        if session.phase is not SessionPhase.WAITING:
            expected = session.charger_id
            assignment = assignment_by_request.get(session.request_id)
            if assignment is None or assignment.charger_id != expected:
                raise ValueError("connected session charger lock violated")
        elif session.remaining_energy_kwh > ENERGY_TOLERANCE_KWH and session.request_id not in assignment_by_request:
            raise ValueError("incomplete waiting protected session lacks assignment")
    if candidate_served:
        if candidate is None or candidate.request_id not in assignment_by_request:
            raise ValueError("served candidate lacks assignment")
    elif candidate is not None and candidate.request_id in assignment_by_request:
        raise ValueError("unserved candidate must not have assignment")
    for assignment in assignments:
        assignment_session = sessions.get(assignment.request_id)
        charger = charger_by_id.get(assignment.charger_id)
        if assignment_session is None or charger is None or assignment.station_id != station.id:
            raise ValueError("assignment reference is invalid")
        if assignment_session.connector_type is not charger.connector_type:
            raise ValueError("assignment connector mismatch")
        if charger.status is ChargerStatus.FAULTED and assignment_session.phase is not SessionPhase.CONNECTED_COMPLETE:
            raise ValueError("faulted charger cannot receive an incomplete assignment")
        if assignment.occupancy_start_minute not in breakpoints:
            raise ValueError("assignment start must be canonical")
        if assignment.occupancy_start_minute < assignment_session.earliest_start_minute:
            raise ValueError("assignment starts before eligibility")
    _verify_occupancy(optimization_input, assignments, charger_by_id)
    energy_by_request: defaultdict[str, float] = defaultdict(float)
    segment_power: defaultdict[tuple[int, int], float] = defaultdict(float)
    for charging_slice in slices:
        slice_session = sessions.get(charging_slice.request_id)
        charger = charger_by_id.get(charging_slice.charger_id)
        assignment = assignment_by_request.get(charging_slice.request_id)
        if slice_session is None or charger is None or assignment is None:
            raise ValueError("charging slice lacks a valid session/charger/assignment")
        if charging_slice.station_id != station.id:
            raise ValueError("charging slice station mismatch")
        if charging_slice.start_minute not in breakpoints or charging_slice.end_minute not in breakpoints:
            raise ValueError("charging slice boundaries must be canonical")
        if (charging_slice.start_minute, charging_slice.end_minute) not in segments:
            raise ValueError("charging slice must equal exactly one canonical segment")
        if charging_slice.end_minute <= charging_slice.start_minute:
            raise ValueError("charging slice must have positive duration")
        if charging_slice.start_minute < optimization_input.current_minute:
            raise ValueError("past execution must remain immutable")
        if (
            charging_slice.start_minute < slice_session.earliest_start_minute
            or charging_slice.end_minute > slice_session.energy_deadline_minute
        ):
            raise ValueError("charging slice is outside session eligibility")
        if (
            isinstance(charging_slice.allocated_power_kw, bool)
            or not isinstance(charging_slice.allocated_power_kw, int | float)
            or not math.isfinite(charging_slice.allocated_power_kw)
            or charging_slice.allocated_power_kw <= 0
        ):
            raise ValueError("charging slice power must be positive")
        if slice_session.phase is SessionPhase.CONNECTED_COMPLETE:
            raise ValueError("connected complete session must receive zero power")
        if charger.status is ChargerStatus.FAULTED:
            raise ValueError("faulted charger must receive zero power")
        if charging_slice.allocated_power_kw > slice_session.max_power_kw + POWER_TOLERANCE_KW:
            raise ValueError("EV power cap violated")
        if charging_slice.allocated_power_kw > charger.max_power_kw + POWER_TOLERANCE_KW:
            raise ValueError("charger power cap violated")
        if assignment.charger_id != charging_slice.charger_id:
            raise ValueError("charging slice charger does not match assignment")
        energy_by_request[charging_slice.request_id] += (
            charging_slice.allocated_power_kw * (charging_slice.end_minute - charging_slice.start_minute) / 60.0
        )
        segment_power[(charging_slice.start_minute, charging_slice.end_minute)] += charging_slice.allocated_power_kw
    for total_power in segment_power.values():
        if total_power > station.site_power_cap_kw + POWER_TOLERANCE_KW:
            raise ValueError("site power cap violated")
    for session in optimization_input.existing_sessions:
        if session.phase is SessionPhase.CONNECTED_COMPLETE:
            continue
        if abs(energy_by_request[session.request_id] - session.remaining_energy_kwh) > ENERGY_TOLERANCE_KWH:
            raise ValueError("protected session energy target violated")
    if candidate is not None:
        delivered = energy_by_request[candidate.request_id]
        if candidate_served and abs(delivered - candidate.required_energy_kwh) > ENERGY_TOLERANCE_KWH:
            raise ValueError("candidate energy target violated")
        if not candidate_served and delivered > ENERGY_TOLERANCE_KWH:
            raise ValueError("unserved candidate received energy")


def _verify_occupancy(
    optimization_input: StationOptimizationInput,
    assignments: tuple[SessionAssignment, ...],
    charger_by_id: Mapping[str, Charger],
) -> None:
    breakpoints = canonical_breakpoints(optimization_input)
    for start, _ in zip(breakpoints, breakpoints[1:]):
        occupied: set[str] = set()
        for assignment in assignments:
            if assignment.occupancy_start_minute <= start:
                if assignment.charger_id in occupied:
                    raise ValueError("charger physical occupancy violated")
                occupied.add(assignment.charger_id)


def _candidate_session(candidate: CandidateRequest) -> FlexibleSession:
    return FlexibleSession(
        request_id=candidate.request_id,
        station_id=candidate.station_id,
        connector_type=candidate.connector_type,
        earliest_start_minute=candidate.earliest_start_minute,
        energy_deadline_minute=candidate.energy_deadline_minute,
        expected_departure_minute=None,
        remaining_energy_kwh=candidate.required_energy_kwh,
        max_power_kw=candidate.max_power_kw,
        phase=SessionPhase.WAITING,
        charger_id=None,
    )
