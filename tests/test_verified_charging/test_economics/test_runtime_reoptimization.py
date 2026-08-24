from __future__ import annotations

from copy import deepcopy
from decimal import Decimal

from src.verified_charging.domain.charging import Charger, ChargerStatus, ConnectorType, Station
from src.verified_charging.economics import (
    EconomicInputProvenance,
    EconomicProofStatus,
    TariffSchedule,
    TariffWindow,
    reoptimize_runtime_cost_aware,
)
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
from src.verified_charging.runtime.rolling_solver import RollingProofStage, optimize_rolling_view


def _state(*, phase: RuntimePhase = RuntimePhase.WAITING, faulted: bool = False) -> StationRuntimeState:
    session = RuntimeSession(
        "r",
        "s",
        ConnectorType.CCS2,
        0,
        60,
        None,
        5.0,
        60.0,
        phase,
        ServiceStatus.PROTECTED,
        "c1" if phase is not RuntimePhase.WAITING else None,
    )
    return StationRuntimeState(
        0,
        Station(
            "s",
            100.0,
            [Charger("c1", ConnectorType.CCS2, 60.0, ChargerStatus.FAULTED if faulted else ChargerStatus.AVAILABLE)],
        ),
        (session,),
        ReferencePlan.empty(),
        PlanSource.NONE,
        GuaranteeStatus.NONE,
        (),
        0,
        RollingOptimizationConfig(15, 60),
    )


def _tariff(windows: tuple[TariffWindow, ...]) -> TariffSchedule:
    return TariffSchedule("TEST", windows, EconomicInputProvenance.PURE_SYNTHETIC)


def test_legacy_runtime_solver_is_unchanged_and_wrapper_does_not_mutate_state() -> None:
    state = _state()
    before = deepcopy(state)
    first = optimize_rolling_view(build_rolling_view(state, state.reference_plan))
    economic = reoptimize_runtime_cost_aware(
        state, tariff_schedule=_tariff((TariffWindow(0, 60, Decimal("1")),)), expected_currency="TEST"
    )
    second = optimize_rolling_view(build_rolling_view(state, state.reference_plan))
    assert first == second
    assert state == before
    assert economic.rolling_result.verification_status.value == "PASS"


def test_tou_cost_moves_only_future_flexible_power_to_cheaper_window() -> None:
    result = reoptimize_runtime_cost_aware(
        _state(),
        tariff_schedule=_tariff((TariffWindow(0, 15, Decimal("10")), TariffWindow(15, 60, Decimal("1")))),
        expected_currency="TEST",
    )
    assert result.economic_proof_status is EconomicProofStatus.UNPROVEN
    assert result.rolling_result.status.value == "FEASIBLE"
    assert result.rolling_result.solver_metadata.highest_proven_stage is RollingProofStage.PROTECTED_COMPLETION
    assert result.rolling_result.solver_metadata.highest_proven_stage is not RollingProofStage.CANONICAL_SOLUTION
    assert all(item.start_minute >= 15 for item in result.rolling_result.charging_slices)
    assert result.economic_evaluation is not None


def test_connected_lock_is_preserved_and_missing_tariff_is_typed_not_physical() -> None:
    locked = reoptimize_runtime_cost_aware(
        _state(phase=RuntimePhase.CONNECTED_CHARGING),
        tariff_schedule=_tariff((TariffWindow(0, 60, Decimal("1")),)),
        expected_currency="TEST",
    )
    missing = reoptimize_runtime_cost_aware(_state(), tariff_schedule=None, expected_currency="TEST")
    assert locked.rolling_result.assignments[0].charger_id == "c1"
    assert missing.economic_proof_status is EconomicProofStatus.INVALID_INPUT
    assert missing.rolling_result.status.value != "INFEASIBLE"


def test_faulted_charger_is_not_economically_rescued() -> None:
    result = reoptimize_runtime_cost_aware(
        _state(faulted=True), tariff_schedule=_tariff((TariffWindow(0, 60, Decimal("0")),)), expected_currency="TEST"
    )
    assert result.rolling_result.status.value == "INFEASIBLE"
    assert result.economic_proof_status is EconomicProofStatus.NOT_RUN
