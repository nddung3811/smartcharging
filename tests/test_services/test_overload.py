from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

from src.core.config import settings
from src.services.base import utc_now
from src.services.overload import StationOverloadService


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
