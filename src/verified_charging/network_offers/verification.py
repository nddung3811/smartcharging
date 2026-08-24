"""Independent verification of normalized hypothetical station allocations."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from src.verified_charging.domain.charging import ChargerStatus, ConnectorType
from src.verified_charging.optimization.contracts import (
    ENERGY_TOLERANCE_KWH,
    POWER_TOLERANCE_KW,
    CandidateRequest,
    ChargingSlice,
    SessionAssignment,
)
from src.verified_charging.runtime.adapter import RollingOptimizationView


@dataclass(frozen=True, slots=True)
class _Demand:
    request_id: str
    connector_type: ConnectorType
    energy_kwh: float
    max_power_kw: float
    earliest_start_minute: int
    deadline_minute: int
    locked_charger_id: str | None


def verify_station_allocation(
    view: RollingOptimizationView,
    candidate: CandidateRequest,
    assignments: tuple[SessionAssignment, ...],
    slices: tuple[ChargingSlice, ...],
    completion_by_request: tuple[tuple[str, int], ...],
) -> tuple[bool, str | None]:
    """Verify the normalized existing-plus-candidate plan without solver trust."""
    try:
        _verify(view, candidate, assignments, slices, completion_by_request)
    except ValueError as error:
        return False, str(error)
    return True, None


def _verify(
    view: RollingOptimizationView,
    candidate: CandidateRequest,
    assignments: tuple[SessionAssignment, ...],
    slices: tuple[ChargingSlice, ...],
    completion_by_request: tuple[tuple[str, int], ...],
) -> None:
    demands = {
        item.request_id: _Demand(
            item.request_id,
            item.connector_type,
            item.remaining_energy_kwh,
            item.max_power_kw,
            item.earliest_start_minute,
            item.energy_deadline_minute,
            item.locked_charger_id,
        )
        for item in view.protected_sessions
    }
    demands[candidate.request_id] = _Demand(
        candidate.request_id,
        candidate.connector_type,
        candidate.required_energy_kwh,
        candidate.max_power_kw,
        candidate.earliest_start_minute,
        candidate.energy_deadline_minute,
        None,
    )
    assignment_by_request = {item.request_id: item for item in assignments}
    if len(assignment_by_request) != len(assignments) or set(assignment_by_request) != set(demands):
        raise ValueError("assignment set mismatch")
    chargers = {item.charger_id: item for item in view.station.chargers}
    fixed = {item.charger_id: item.request_id for item in view.fixed_occupancies}
    waiting_chargers: set[str] = set()
    for request_id, demand in demands.items():
        assignment = assignment_by_request[request_id]
        charger = chargers.get(assignment.charger_id)
        if (
            assignment.station_id != view.station.station_id
            or charger is None
            or charger.status is ChargerStatus.FAULTED
            or charger.connector_type is not demand.connector_type
        ):
            raise ValueError("assignment charger invalid")
        if demand.locked_charger_id is not None:
            if assignment.charger_id != demand.locked_charger_id or fixed.get(assignment.charger_id) != request_id:
                raise ValueError("connected charger lock violated")
        else:
            if assignment.charger_id in fixed or assignment.charger_id in waiting_chargers:
                raise ValueError("waiting assignment violates occupancy")
            waiting_chargers.add(assignment.charger_id)
            if assignment.occupancy_start_minute < demand.earliest_start_minute:
                raise ValueError("occupancy starts before eligibility")

    segments = {(item.start_minute, item.end_minute) for item in view.canonical_segments}
    energy: defaultdict[str, float] = defaultdict(float)
    segment_power: defaultdict[tuple[int, int], float] = defaultdict(float)
    for item in slices:
        slice_demand = demands.get(item.request_id)
        slice_assignment = assignment_by_request.get(item.request_id)
        slice_charger = chargers.get(item.charger_id)
        if slice_demand is None or slice_assignment is None or slice_charger is None:
            raise ValueError("slice reference invalid")
        if slice_assignment.charger_id != item.charger_id or item.station_id != view.station.station_id:
            raise ValueError("slice assignment mismatch")
        if (item.start_minute, item.end_minute) not in segments:
            raise ValueError("slice must equal a canonical segment")
        if item.start_minute < slice_demand.earliest_start_minute or item.end_minute > slice_demand.deadline_minute:
            raise ValueError("slice outside eligibility")
        if (
            item.allocated_power_kw <= POWER_TOLERANCE_KW
            or item.allocated_power_kw > slice_demand.max_power_kw + POWER_TOLERANCE_KW
            or item.allocated_power_kw > slice_charger.max_power_kw + POWER_TOLERANCE_KW
        ):
            raise ValueError("slice power invalid")
        energy[item.request_id] += item.allocated_power_kw * (item.end_minute - item.start_minute) / 60.0
        segment_power[(item.start_minute, item.end_minute)] += item.allocated_power_kw
    if any(value > view.station.site_power_cap_kw + POWER_TOLERANCE_KW for value in segment_power.values()):
        raise ValueError("site power cap exceeded")
    for request_id, demand in demands.items():
        if abs(energy[request_id] - demand.energy_kwh) > ENERGY_TOLERANCE_KWH:
            raise ValueError("energy target mismatch")
    completions = dict(completion_by_request)
    if set(completions) != set(demands):
        raise ValueError("completion metadata mismatch")
    segment_ends = {item.end_minute for item in view.canonical_segments}
    if any(value not in segment_ends for value in completions.values()):
        raise ValueError("completion is not canonical")
    for request_id, demand in demands.items():
        cumulative = 0.0
        derived_completion: int | None = None
        for item in sorted(
            (value for value in slices if value.request_id == request_id),
            key=lambda value: value.end_minute,
        ):
            cumulative += item.allocated_power_kw * (item.end_minute - item.start_minute) / 60.0
            if cumulative >= demand.energy_kwh - ENERGY_TOLERANCE_KWH:
                derived_completion = item.end_minute
                break
        if completions[request_id] != derived_completion:
            raise ValueError("completion metadata is not the first normalized completion breakpoint")
