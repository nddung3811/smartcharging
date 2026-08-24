from __future__ import annotations

from copy import deepcopy
from decimal import Decimal

import pytest

from src.verified_charging.domain import Charger, ConnectorType, Station
from src.verified_charging.economics import (
    CostComponentStatus,
    CostUnavailableReason,
    DemandChargeInput,
    EconomicInputProvenance,
    TariffSchedule,
    TariffWindow,
    evaluate_operating_cost,
)
from src.verified_charging.optimization import (
    CandidateRequest,
    ChargingSlice,
    SessionAssignment,
    StationOptimizationInput,
    optimize_station,
)
from src.verified_charging.optimization.verification import verify_publishable_result
from src.verified_charging.runtime.models import (
    GuaranteeStatus,
    PlanSource,
    ReferencePlan,
    RollingOptimizationConfig,
    StationRuntimeState,
)


def _slice(
    start: int,
    end: int,
    power_kw: float,
    *,
    request_id: str = "request-a",
    charger_id: str = "charger-a",
) -> ChargingSlice:
    return ChargingSlice(request_id, "station-a", charger_id, start, end, power_kw)


def test_kw_times_duration_converts_to_kwh(flat_tariff: TariffSchedule) -> None:
    result = evaluate_operating_cost((_slice(0, 15, 60.0),), tariff=flat_tariff)
    assert result.energy.total_energy_kwh == Decimal("15")


def test_flat_tariff_cost_calculation(flat_tariff: TariffSchedule) -> None:
    result = evaluate_operating_cost((_slice(0, 15, 60.0),), tariff=flat_tariff)
    assert result.status is CostComponentStatus.EVALUATED
    assert result.energy.total_cost == Decimal("3.00")
    assert result.total_cost == Decimal("3.00")


def test_time_of_use_cost_calculation(time_of_use_tariff: TariffSchedule) -> None:
    slices = (_slice(0, 30, 30.0), _slice(30, 60, 30.0, request_id="request-b"))
    result = evaluate_operating_cost(slices, tariff=time_of_use_tariff)
    assert result.energy.total_energy_kwh == Decimal("30")
    assert result.energy.total_cost == Decimal("4.500")


def test_tariff_boundary_splits_one_charging_slice(time_of_use_tariff: TariffSchedule) -> None:
    result = evaluate_operating_cost((_slice(20, 40, 60.0),), tariff=time_of_use_tariff)
    assert tuple((item.start_minute, item.end_minute) for item in result.energy.contributions) == (
        (20, 30),
        (30, 40),
    )
    assert tuple(item.energy_kwh for item in result.energy.contributions) == (Decimal("10"), Decimal("10"))
    assert result.energy.total_cost == Decimal("3.00")


def test_actual_allocated_power_is_used_not_charger_nameplate(flat_tariff: TariffSchedule) -> None:
    charger_nameplate_kw = 60.0
    result = evaluate_operating_cost((_slice(0, 60, 10.0),), tariff=flat_tariff)
    assert charger_nameplate_kw != result.energy.contributions[0].allocated_power_kw
    assert result.energy.total_energy_kwh == Decimal("10")
    assert result.energy.total_cost == Decimal("2.00")


def test_missing_tariff_does_not_fabricate_cost() -> None:
    result = evaluate_operating_cost((_slice(0, 15, 60.0),), tariff=None)
    assert result.status is CostComponentStatus.UNAVAILABLE
    assert result.total_cost is None and result.currency is None
    assert result.energy.status is CostComponentStatus.UNAVAILABLE
    assert result.energy.total_energy_kwh is None and result.energy.total_cost is None
    assert result.energy.unavailable_reason is CostUnavailableReason.TARIFF_NOT_SUPPLIED


def test_tariff_coverage_gap_returns_unavailable() -> None:
    tariff = TariffSchedule(
        "TEST_CURRENCY",
        (TariffWindow(0, 10, Decimal("0.10")),),
        EconomicInputProvenance.PURE_SYNTHETIC,
    )
    result = evaluate_operating_cost((_slice(0, 15, 60.0),), tariff=tariff)
    assert result.energy.status is CostComponentStatus.UNAVAILABLE
    assert result.energy.contributions == ()
    assert result.energy.unavailable_reason is CostUnavailableReason.TARIFF_COVERAGE_GAP


def test_optional_peak_metric_and_cost_are_explicit(flat_tariff: TariffSchedule) -> None:
    slices = (
        _slice(0, 30, 40.0),
        _slice(15, 45, 30.0, request_id="request-b", charger_id="charger-b"),
    )
    metric_only = evaluate_operating_cost(slices, tariff=flat_tariff)
    assert metric_only.peak.site_peak_power_kw == Decimal("70.0")
    assert metric_only.peak.cost_status is CostComponentStatus.DISABLED
    assert metric_only.peak.contribution is None
    assert metric_only.peak.unavailable_reason is CostUnavailableReason.DEMAND_COEFFICIENT_NOT_SUPPLIED

    coefficient = DemandChargeInput(
        "TEST_CURRENCY",
        Decimal("5"),
        EconomicInputProvenance.PURE_SYNTHETIC,
    )
    with_cost = evaluate_operating_cost(slices, tariff=flat_tariff, demand_charge=coefficient)
    assert with_cost.peak.cost_status is CostComponentStatus.EVALUATED
    assert with_cost.peak.contribution is not None
    assert with_cost.peak.contribution.cost == Decimal("350.0")
    assert with_cost.peak.contribution.provenance is EconomicInputProvenance.PURE_SYNTHETIC
    assert with_cost.total_cost == with_cost.energy.total_cost + Decimal("350.0")


def test_two_verified_feasible_plans_can_have_different_energy_cost(time_of_use_tariff: TariffSchedule) -> None:
    station = Station("station-a", 100.0, [Charger("charger-a", ConnectorType.CCS2, 60.0)])
    candidate = CandidateRequest("candidate", "station-a", ConnectorType.CCS2, 0, 60, 10.0, 60.0)
    optimization_input = StationOptimizationInput(0, 60, 15, station, (), candidate)
    cheap_slice = _slice(0, 15, 40.0, request_id="candidate")
    expensive_slice = _slice(30, 45, 40.0, request_id="candidate")
    cheap_assignment = SessionAssignment("candidate", "station-a", "charger-a", 0)
    expensive_assignment = SessionAssignment("candidate", "station-a", "charger-a", 30)
    assert verify_publishable_result(optimization_input, (cheap_assignment,), (cheap_slice,), candidate_served=True)[0]
    assert verify_publishable_result(
        optimization_input,
        (expensive_assignment,),
        (expensive_slice,),
        candidate_served=True,
    )[0]

    cheaper = evaluate_operating_cost((cheap_slice,), tariff=time_of_use_tariff)
    expensive = evaluate_operating_cost((expensive_slice,), tariff=time_of_use_tariff)
    assert cheaper.energy.total_energy_kwh == expensive.energy.total_energy_kwh == Decimal("10")
    assert cheaper.energy.total_cost is not None and expensive.energy.total_cost is not None
    assert cheaper.energy.total_cost < expensive.energy.total_cost


def test_provenance_is_preserved(flat_tariff: TariffSchedule) -> None:
    result = evaluate_operating_cost((_slice(0, 15, 60.0),), tariff=flat_tariff)
    assert result.energy.provenance is EconomicInputProvenance.PURE_SYNTHETIC
    assert result.input_provenance == (EconomicInputProvenance.PURE_SYNTHETIC,)


def test_evaluator_does_not_mutate_canonical_runtime_state(flat_tariff: TariffSchedule) -> None:
    station = Station("station-a", 100.0, [Charger("charger-a", ConnectorType.CCS2, 60.0)])
    state = StationRuntimeState(
        0,
        station,
        (),
        ReferencePlan((), (_slice(0, 15, 60.0),)),
        PlanSource.OPTIMIZED,
        GuaranteeStatus.FULL,
        (),
        0,
        RollingOptimizationConfig(15, 60),
    )
    before = deepcopy(state)
    evaluate_operating_cost(state.reference_plan.charging_slices, tariff=flat_tariff)
    assert state == before


def test_evaluator_consumes_real_canonical_m3_result(flat_tariff: TariffSchedule) -> None:
    station = Station("station-a", 100.0, [Charger("charger-a", ConnectorType.CCS2, 60.0)])
    candidate = CandidateRequest(
        "candidate",
        "station-a",
        ConnectorType.CCS2,
        0,
        60,
        10.0,
        60.0,
    )
    optimization_result = optimize_station(StationOptimizationInput(0, 60, 15, station, (), candidate))
    assert optimization_result.verification_status.value == "PASS"

    result = evaluate_operating_cost(optimization_result.charging_slices, tariff=flat_tariff)
    assert result.status is CostComponentStatus.EVALUATED
    assert result.energy.total_energy_kwh == pytest.approx(Decimal("10"))
    assert {item.request_id for item in result.energy.contributions} == {"candidate"}
