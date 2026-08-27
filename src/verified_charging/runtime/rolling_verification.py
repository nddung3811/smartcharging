"""Independent verification for normalized M3.2 rolling plans."""

from __future__ import annotations

from collections import defaultdict

from src.verified_charging.domain.charging import ChargerStatus
from src.verified_charging.optimization.contracts import (
    ENERGY_TOLERANCE_KWH,
    POWER_TOLERANCE_KW,
    ChargingSlice,
    SessionAssignment,
)
from src.verified_charging.runtime.adapter import RollingOptimizationView


def verify_rolling_plan(
    view: RollingOptimizationView,
    assignments: tuple[SessionAssignment, ...],
    slices: tuple[ChargingSlice, ...],
    completion_by_request: tuple[tuple[str, int], ...],
) -> tuple[bool, str | None]:
    try:
        _verify(view, assignments, slices, completion_by_request)
    except ValueError as error:
        return False, str(error)
    return True, None


def _verify(
    view: RollingOptimizationView,
    assignments: tuple[SessionAssignment, ...],
    slices: tuple[ChargingSlice, ...],
    completion_by_request: tuple[tuple[str, int], ...],
) -> None:
    sessions = {item.request_id: item for item in view.protected_sessions}
    chargers = {item.charger_id: item for item in view.station.chargers}
    segments = {(item.start_minute, item.end_minute) for item in view.canonical_segments}
    assignment_by_request = {item.request_id: item for item in assignments}
    if len(assignment_by_request) != len(assignments) or set(assignment_by_request) != set(sessions):
        raise ValueError("protected assignment set mismatch")
    fixed = {item.charger_id: item.request_id for item in view.fixed_occupancies}
    waiting_chargers: set[str] = set()
    for request_id, session in sessions.items():
        assignment = assignment_by_request[request_id]
        charger = chargers.get(assignment.charger_id)
        if charger is None or charger.connector_type is not session.connector_type:
            raise ValueError("assignment charger invalid")
        if charger.status is ChargerStatus.FAULTED:
            raise ValueError("faulted charger assignment")
        if session.locked_charger_id is not None:
            if assignment.charger_id != session.locked_charger_id:
                raise ValueError("connected charger lock violated")
            if fixed.get(assignment.charger_id) != request_id:
                raise ValueError("connected owner occupancy mismatch")
        else:
            if assignment.charger_id in fixed or assignment.charger_id in waiting_chargers:
                raise ValueError("waiting assignment violates occupancy")
            waiting_chargers.add(assignment.charger_id)
            if assignment.occupancy_start_minute < session.earliest_start_minute:
                raise ValueError("waiting occupancy starts before eligibility")
    energy: defaultdict[str, float] = defaultdict(float)
    segment_power: defaultdict[tuple[int, int], float] = defaultdict(float)
    for item in slices:
        slice_session = sessions.get(item.request_id)
        slice_assignment = assignment_by_request.get(item.request_id)
        slice_charger = chargers.get(item.charger_id)
        if slice_session is None or slice_assignment is None or slice_charger is None:
            raise ValueError("slice reference invalid")
        if item.station_id != view.station.station_id or slice_assignment.charger_id != item.charger_id:
            raise ValueError("slice assignment mismatch")
        if (item.start_minute, item.end_minute) not in segments:
            raise ValueError("slice must equal a canonical segment")
        if item.start_minute < view.current_minute:
            raise ValueError("slice is in the past")
        if (
            item.start_minute < slice_session.earliest_start_minute
            or item.end_minute > slice_session.energy_deadline_minute
        ):
            raise ValueError("slice outside eligibility")
        if item.allocated_power_kw <= POWER_TOLERANCE_KW:
            raise ValueError("published slice must carry positive normalized power")
        if item.allocated_power_kw > slice_session.max_power_kw + POWER_TOLERANCE_KW:
            raise ValueError("EV power cap exceeded")
        if item.allocated_power_kw > slice_charger.max_power_kw + POWER_TOLERANCE_KW:
            raise ValueError("charger power cap exceeded")
        energy[item.request_id] += item.allocated_power_kw * (item.end_minute - item.start_minute) / 60.0
        segment_power[(item.start_minute, item.end_minute)] += item.allocated_power_kw
    if any(value > view.station.site_power_cap_kw + POWER_TOLERANCE_KW for value in segment_power.values()):
        raise ValueError("site power cap exceeded")
    for request_id, session in sessions.items():
        if abs(energy[request_id] - session.remaining_energy_kwh) > ENERGY_TOLERANCE_KWH:
            raise ValueError("protected energy target mismatch")
    completion = dict(completion_by_request)
    if set(completion) != set(sessions):
        raise ValueError("completion metadata mismatch")
    segment_ends = {item.end_minute for item in view.canonical_segments}
    if any(value not in segment_ends for value in completion.values()):
        raise ValueError("completion is not canonical")
