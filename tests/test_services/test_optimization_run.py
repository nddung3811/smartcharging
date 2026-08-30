import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from src.db.models.optimization_run import OptimizationRun
from src.services.base import ProvenInfeasibleError
from src.services.optimization_run import OptimizationRunService, stable_input_hash
from src.services.verified_decision import VerifiedDecisionService


def test_optimization_input_hash_is_stable_for_equivalent_json() -> None:
    assert stable_input_hash({"connector": "ccs2", "power": 150}) == stable_input_hash(
        {"power": 150, "connector": "ccs2"}
    )


def test_optimization_result_summary_is_backend_derived() -> None:
    arrival = datetime(2026, 8, 29, 8, tzinfo=UTC)
    offer = SimpleNamespace(
        arrival_at=arrival,
        charging_start_at=arrival + timedelta(minutes=7),
        travel_minutes=12,
        user_energy_fee=Decimal("45000"),
    )
    bundle = SimpleNamespace(state=SimpleNamespace(station_ids=("a", "b")))

    assert VerifiedDecisionService._optimization_result_summary(bundle, [offer]) == {
        "candidate_count": 2,
        "verified_offer_count": 1,
        "expected_waiting_minutes": 7,
        "travel_minutes": 12,
        "estimated_cost_vnd": "45000",
        "load_before_kw": None,
        "load_after_kw": None,
        "baseline_saving_vnd": None,
        "infeasibility_reason": None,
    }


def test_optimization_failure_status_is_explicit() -> None:
    assert VerifiedDecisionService._optimization_failure_status(RuntimeError()) == "failed"


@pytest.mark.asyncio
async def test_failed_recommendation_finishes_durable_audit_run() -> None:
    request = SimpleNamespace(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        vehicle_id=uuid.uuid4(),
        current_soc=Decimal("30"),
        target_soc=Decimal("80"),
        required_energy_kwh=Decimal("20"),
        earliest_start_time=datetime(2026, 8, 29, 8, tzinfo=UTC),
        departure_time=datetime(2026, 8, 29, 10, tzinfo=UTC),
        connector_capabilities=[{"connector_type": "ccs2", "max_power_kw": "120"}],
        max_search_radius_km=Decimal("5"),
    )
    run = SimpleNamespace(id=uuid.uuid4())
    service = VerifiedDecisionService(SimpleNamespace())
    service._request_for_actor = AsyncMock(return_value=request)
    service._validate_request = lambda _: None
    service._recommend_with_audit = AsyncMock(side_effect=ProvenInfeasibleError("no offer"))

    with (
        patch("src.services.verified_decision.OptimizationRunService.start_durable", AsyncMock(return_value=run)),
        patch("src.services.verified_decision.OptimizationRunService.finish_durable", AsyncMock()) as finish,
        pytest.raises(ProvenInfeasibleError),
    ):
        await service.recommend(request.id, SimpleNamespace())

    assert finish.await_args.kwargs["status"] == "infeasible"
    assert finish.await_args.kwargs["error_code"] == "PROVENINFEASIBLEERROR"


@pytest.mark.asyncio
async def test_offer_flush_failure_never_marks_run_succeeded() -> None:
    request = SimpleNamespace(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        vehicle_id=uuid.uuid4(),
        current_soc=Decimal("30"),
        target_soc=Decimal("80"),
        required_energy_kwh=Decimal("20"),
        earliest_start_time=datetime(2026, 8, 29, 8, tzinfo=UTC),
        departure_time=datetime(2026, 8, 29, 10, tzinfo=UTC),
        connector_capabilities=[{"connector_type": "ccs2", "max_power_kw": "120"}],
        max_search_radius_km=Decimal("5"),
    )
    run = SimpleNamespace(id=uuid.uuid4())
    service = VerifiedDecisionService(SimpleNamespace())
    service._request_for_actor = AsyncMock(return_value=request)
    service._validate_request = lambda _: None
    service._recommend_with_audit = AsyncMock(
        side_effect=RuntimeError("simulated verified offer flush failure")
    )

    with (
        patch(
            "src.services.verified_decision.OptimizationRunService.start_durable",
            AsyncMock(return_value=run),
        ),
        patch(
            "src.services.verified_decision.OptimizationRunService.finish_durable",
            AsyncMock(),
        ) as durable_finish,
        patch(
            "src.services.verified_decision.OptimizationRunService.finish_in_transaction",
            AsyncMock(),
        ) as success_finish,
        pytest.raises(RuntimeError, match="flush failure"),
    ):
        await service.recommend(request.id, SimpleNamespace())

    success_finish.assert_not_awaited()
    assert durable_finish.await_args.kwargs["status"] == "failed"


@pytest.mark.asyncio
async def test_success_finish_uses_the_business_transaction_session() -> None:
    run = SimpleNamespace(id=uuid.uuid4())
    session = SimpleNamespace(get=AsyncMock(return_value=run))
    service = OptimizationRunService(session)
    service.finish = AsyncMock(return_value=run)

    result = await service.finish_in_transaction(
        run.id,
        status="succeeded",
        duration_ms=12,
        result_summary={"verified_offer_count": 1},
    )

    assert result is run
    session.get.assert_awaited_once_with(OptimizationRun, run.id)
    service.finish.assert_awaited_once_with(
        run,
        status="succeeded",
        duration_ms=12,
        result_summary={"verified_offer_count": 1},
    )
