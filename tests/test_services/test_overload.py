from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.core.config import settings
from src.services.base import utc_now
from src.services.overload import ReductionCandidate, StationOverloadService


def telemetry(ratio: str, *, age_seconds: int = 0):
    limit = Decimal("100")
    return SimpleNamespace(
        measured_at=utc_now() - timedelta(seconds=age_seconds),
        total_load_kw=limit * Decimal(ratio),
        power_limit_kw=limit,
    )


def service() -> StationOverloadService:
    return StationOverloadService(MagicMock(), MagicMock(), MagicMock())


def test_overload_requires_configured_consecutive_samples() -> None:
    samples = [telemetry("0.95") for _ in range(settings.overload_debounce_ticks - 1)]

    assert service()._sustained_overload(samples) is False


def test_overload_triggers_after_sustained_fresh_samples() -> None:
    samples = [telemetry("0.90") for _ in range(settings.overload_debounce_ticks)]

    assert service()._sustained_overload(samples) is True


def test_overload_rejects_stale_or_recovered_samples() -> None:
    stale = [
        telemetry(
            "0.95", age_seconds=settings.overload_telemetry_max_age_seconds + 1
        )
        for _ in range(settings.overload_debounce_ticks)
    ]
    recovered = [telemetry("0.95") for _ in range(settings.overload_debounce_ticks)]
    recovered[-1] = telemetry("0.89")

    assert service()._sustained_overload(stale) is False
    assert service()._sustained_overload(recovered) is False


@pytest.mark.asyncio
async def test_partial_safe_reduction_still_creates_hitl() -> None:
    overload = service()
    station_id = "station-1"
    charging_session = SimpleNamespace(id="session-1", current_power_kw=Decimal("20"))
    overload.telemetry = SimpleNamespace(
        list_recent_for_station=AsyncMock(
            return_value=[
                telemetry("0.95") for _ in range(settings.overload_debounce_ticks)
            ]
        )
    )
    overload.approvals = SimpleNamespace(
        list_pending_system_overload_for_station=AsyncMock(return_value=[])
    )
    overload._candidates = AsyncMock(
        return_value=[
            ReductionCandidate(
                session=charging_session,
                user_id="user-1",
                proposed_power_kw=Decimal("15"),
                reduction_kw=Decimal("5"),
                score=Decimal("1"),
                deadline_slack_minutes=Decimal("30"),
            )
        ]
    )
    overload.proactive = SimpleNamespace(trigger_system_approval=AsyncMock())

    created = await overload.process_station(station_id)

    assert created == 1
    context = overload.proactive.trigger_system_approval.await_args.kwargs["context"]
    assert context["residual_overload_kw"] == "5.00"
