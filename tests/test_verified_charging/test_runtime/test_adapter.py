from __future__ import annotations

from copy import deepcopy
from dataclasses import replace

from src.verified_charging.domain.charging import Charger, ChargerStatus, ConnectorType, Station
from src.verified_charging.optimization.contracts import ChargingSlice, SessionAssignment
from src.verified_charging.runtime.adapter import build_rolling_view
from src.verified_charging.runtime.models import (
    GuaranteeStatus,
    PlanSource,
    ReferencePlan,
    RollingOptimizationConfig,
    RuntimePhase,
    RuntimeSession,
    ServiceStatus,
    StationRuntimeState,
)


def _state(
    *,
    phase: RuntimePhase = RuntimePhase.WAITING,
    service: ServiceStatus = ServiceStatus.PROTECTED,
    charger_id: str | None = None,
    remaining: float = 5.0,
) -> StationRuntimeState:
    station = Station(
        "s",
        100.0,
        [
            Charger("c1", ConnectorType.CCS2, 60.0),
            Charger("c2", ConnectorType.CCS2, 60.0),
        ],
    )
    session = RuntimeSession(
        "r",
        "s",
        ConnectorType.CCS2,
        0,
        60,
        None,
        remaining,
        60.0,
        phase,
        service,
        charger_id,
    )
    return StationRuntimeState(
        0,
        station,
        (session,),
        ReferencePlan.empty(),
        PlanSource.NONE,
        GuaranteeStatus.NONE,
        (),
        0,
        RollingOptimizationConfig(15, 60),
    )


def test_solver_complete_view_copies_station_chargers_and_connected_lock() -> None:
    state = _state(phase=RuntimePhase.CONNECTED_CHARGING, charger_id="c1")
    view = build_rolling_view(state, ReferencePlan.empty())
    assert view.current_minute == 0 and view.slot_minutes == 15
    assert view.station.station_id == "s" and view.station.site_power_cap_kw == 100.0
    assert [(item.charger_id, item.max_power_kw, item.status) for item in view.station.chargers] == [
        ("c1", 60.0, ChargerStatus.AVAILABLE),
        ("c2", 60.0, ChargerStatus.AVAILABLE),
    ]
    assert view.protected_sessions[0].locked_charger_id == "c1"
    assert view.fixed_occupancies[0].charger_id == "c1"
    assert view.fixed_occupancies[0].request_id == "r"


def test_waiting_has_total_reference_assignment_and_no_occupancy() -> None:
    state = _state()
    without = build_rolling_view(state, ReferencePlan.empty())
    assert without.fixed_occupancies == ()
    assert [(item.request_id, item.charger_id) for item in without.reference_assignments] == [("r", None)]
    prior = ReferencePlan((SessionAssignment("r", "s", "c2", 5),), ())
    with_assignment = build_rolling_view(state, prior)
    assert with_assignment.reference_assignments[0].charger_id == "c2"


def test_disrupted_and_complete_are_occupancy_not_obligation() -> None:
    disrupted = _state(
        phase=RuntimePhase.CONNECTED_CHARGING,
        service=ServiceStatus.DISRUPTED,
        charger_id="c1",
    )
    view = build_rolling_view(disrupted, ReferencePlan.empty())
    assert view.protected_sessions == () and view.fixed_occupancies[0].request_id == "r"
    complete = _state(phase=RuntimePhase.CONNECTED_COMPLETE, charger_id="c1", remaining=0.0)
    complete_view = build_rolling_view(complete, ReferencePlan.empty())
    assert complete_view.protected_sessions == ()
    assert complete_view.fixed_occupancies[0].phase is RuntimePhase.CONNECTED_COMPLETE


def test_reference_clipping_segments_and_activity_regridding() -> None:
    state = replace(_state(), current_minute=10)
    prior = ReferencePlan(
        (SessionAssignment("r", "s", "c2", 0),),
        (
            ChargingSlice("r", "s", "c2", 0, 5, 20.0),
            ChargingSlice("r", "s", "c2", 5, 20, 20.0),
        ),
    )
    view = build_rolling_view(state, prior)
    assert [(item.start_minute, item.end_minute) for item in view.retained_reference_slices] == [(10, 20)]
    assert (10, 20) in [(item.start_minute, item.end_minute) for item in view.canonical_segments]
    activity = {(item.segment_start_minute, item.segment_end_minute): item.active for item in view.reference_activity}
    assert activity[(10, 20)] is True
    assert all(item.start_minute >= 10 for item in view.canonical_segments)


def test_view_is_deterministic_and_does_not_mutate_state_or_reference() -> None:
    state = _state()
    prior = ReferencePlan(
        (SessionAssignment("r", "s", "c1", 0),),
        (
            ChargingSlice("r", "s", "c1", 15, 30, 20.0),
            ChargingSlice("r", "s", "c1", 0, 15, 20.0),
        ),
    )
    state_before, prior_before = deepcopy(state), deepcopy(prior)
    first = build_rolling_view(state, prior)
    reordered = ReferencePlan(prior.assignments, tuple(reversed(prior.charging_slices)))
    second = build_rolling_view(state, reordered)
    assert first == second
    assert state == state_before and prior == prior_before


def test_reference_activity_below_tolerance_is_inactive_total_matrix() -> None:
    state = _state()
    prior = ReferencePlan(
        (),
        (ChargingSlice("r", "s", "c1", 0, 15, 0.000001),),
    )
    view = build_rolling_view(state, prior)
    assert len(view.reference_activity) == len(view.canonical_segments)
    assert not any(item.active for item in view.reference_activity)


def test_requalification_view_horizon_includes_provisional_deadline() -> None:
    state = _state(phase=RuntimePhase.CONNECTED_CHARGING, service=ServiceStatus.DISRUPTED, charger_id="c1")
    state = replace(state, rolling_config=state.rolling_config.__class__(15, 30))
    session = replace(state.sessions[0], energy_deadline_minute=60)
    state = replace(state, sessions=(session,))
    view = build_rolling_view(state, ReferencePlan.empty(), requalify_request_id="r")
    assert view.horizon_end_minute == 60
    assert view.canonical_segments[-1].end_minute == 60
