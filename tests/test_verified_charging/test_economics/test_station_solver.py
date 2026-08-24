from __future__ import annotations

from decimal import Decimal

import cvxpy as cp
import pytest

import src.verified_charging.economics.station_solver as solver_module
from src.verified_charging.domain.charging import Charger, ConnectorType, Station
from src.verified_charging.economics import (
    CostAwareStationOptimizationInput,
    EconomicInputProvenance,
    EconomicProofStatus,
    TariffSchedule,
    TariffWindow,
    optimize_station_cost_aware,
)
from src.verified_charging.optimization import (
    CandidateRequest,
    FlexibleSession,
    SessionPhase,
    StationOptimizationInput,
    optimize_station,
)


def _station() -> Station:
    return Station("station-a", 60.0, [Charger("c1", ConnectorType.CCS2, 60.0)])


def _input(*, energy: float = 10.0, existing: tuple[FlexibleSession, ...] = ()) -> StationOptimizationInput:
    candidate = CandidateRequest("candidate", "station-a", ConnectorType.CCS2, 0, 60, energy, 60.0)
    return StationOptimizationInput(0, 60, 15, _station(), existing, candidate)


def _request(
    input_value: StationOptimizationInput, windows: tuple[TariffWindow, ...]
) -> CostAwareStationOptimizationInput:
    return CostAwareStationOptimizationInput(
        input_value,
        TariffSchedule("TEST", windows, EconomicInputProvenance.PURE_SYNTHETIC),
        "TEST",
    )


def _flat() -> tuple[TariffWindow, ...]:
    return (TariffWindow(0, 60, Decimal("1")),)


def test_cost_aware_entry_is_opt_in_and_legacy_result_is_unchanged() -> None:
    input_value = _input()
    before = optimize_station(input_value)
    economic = optimize_station_cost_aware(_request(input_value, _flat()))
    after = optimize_station(input_value)
    assert before == after
    assert economic.station_result.candidate_served is True
    assert economic.economic_proof_status is EconomicProofStatus.PROVEN_OPTIMAL


def test_cheaper_tou_is_selected_after_candidate_service_is_frozen() -> None:
    result = optimize_station_cost_aware(
        _request(
            _input(),
            (TariffWindow(0, 15, Decimal("10")), TariffWindow(15, 60, Decimal("1"))),
        )
    )
    assert result.economic_proof_status is EconomicProofStatus.PROVEN_OPTIMAL
    assert result.station_result.candidate_served is True
    assert all(item.start_minute >= 15 for item in result.station_result.charging_slices)


def test_cost_cannot_sacrifice_candidate_service() -> None:
    result = optimize_station_cost_aware(
        _request(
            _input(energy=45.0),
            (TariffWindow(0, 45, Decimal("100")), TariffWindow(45, 60, Decimal("0"))),
        )
    )
    assert result.economic_proof_status is EconomicProofStatus.PROVEN_OPTIMAL
    assert result.station_result.candidate_served is True
    assert any(item.start_minute < 45 for item in result.station_result.charging_slices)


def test_close_decimal_coefficients_fail_closed_when_integer_backend_admission_is_unsafe() -> None:
    result = optimize_station_cost_aware(
        _request(
            _input(),
            (
                TariffWindow(0, 15, Decimal("1.00000000000000002")),
                TariffWindow(15, 60, Decimal("1.00000000000000001")),
            ),
        )
    )
    assert result.economic_proof_status is EconomicProofStatus.UNSUPPORTED_ECONOMIC_CONTEXT


def test_negative_tariff_cancellation_remains_exactly_compilable() -> None:
    result = optimize_station_cost_aware(
        _request(_input(), (TariffWindow(0, 15, Decimal("-1")), TariffWindow(15, 60, Decimal("1"))))
    )
    assert result.economic_proof_status is EconomicProofStatus.PROVEN_OPTIMAL
    assert result.economic_evaluation is not None


def test_missing_post_service_tariff_coverage_is_invalid_not_physical_infeasibility() -> None:
    result = optimize_station_cost_aware(_request(_input(), (TariffWindow(0, 15, Decimal("1")),)))
    assert result.economic_proof_status is EconomicProofStatus.INVALID_INPUT
    assert result.station_result.status.value != "INFEASIBLE"


def test_timeout_is_unproven(monkeypatch: pytest.MonkeyPatch) -> None:
    class _Limited:
        status = cp.USER_LIMIT
        value = None

    monkeypatch.setattr(solver_module, "_run", lambda *_args, **_kwargs: _Limited())
    result = optimize_station_cost_aware(_request(_input(), _flat()))
    assert result.economic_proof_status is EconomicProofStatus.UNPROVEN


def test_protected_session_only_is_economically_evaluated() -> None:
    existing = FlexibleSession(
        "existing", "station-a", ConnectorType.CCS2, 0, 60, None, 10.0, 60.0, SessionPhase.WAITING, None
    )
    input_value = StationOptimizationInput(0, 60, 15, _station(), (existing,))
    result = optimize_station_cost_aware(_request(input_value, _flat()))
    assert result.economic_proof_status is EconomicProofStatus.PROVEN_OPTIMAL
    assert result.station_result.candidate_served is False
    assert result.economic_evaluation is not None


def test_proven_unserved_candidate_still_prices_protected_power() -> None:
    existing = FlexibleSession(
        "existing", "station-a", ConnectorType.CCS2, 0, 60, None, 10.0, 60.0, SessionPhase.WAITING, None
    )
    result = optimize_station_cost_aware(_request(_input(energy=100.0, existing=(existing,)), _flat()))
    assert result.economic_proof_status is EconomicProofStatus.PROVEN_OPTIMAL
    assert result.station_result.candidate_served is False
    assert result.economic_evaluation is not None
    assert result.economic_evaluation.total_cost == Decimal("10.00")


def test_no_candidate_is_economically_evaluated() -> None:
    input_value = StationOptimizationInput(0, 60, 15, _station(), ())
    result = optimize_station_cost_aware(_request(input_value, _flat()))
    assert result.economic_proof_status is EconomicProofStatus.PROVEN_OPTIMAL
    assert result.economic_evaluation is not None


def test_verifier_failure_never_becomes_proven(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(solver_module.m3, "verify_publishable_result", lambda *_args, **_kwargs: (False, "forced"))
    result = optimize_station_cost_aware(_request(_input(), _flat()))
    assert result.economic_proof_status is EconomicProofStatus.RECONCILIATION_FAILED


def test_phase_a_currency_mismatch_does_not_run_the_m3_solver(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(solver_module.m3, "_build_model", lambda *_args, **_kwargs: pytest.fail("M3 must not run"))
    request = CostAwareStationOptimizationInput(
        _input(), TariffSchedule("TEST", _flat(), EconomicInputProvenance.PURE_SYNTHETIC), "OTHER"
    )
    result = optimize_station_cost_aware(request)
    assert result.economic_proof_status is EconomicProofStatus.INVALID_INPUT
