from datetime import datetime, time
from decimal import Decimal
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from src.integrations.verified_charging.economics import build_tariff_schedule
from src.verified_charging.economics.models import EconomicInputProvenance

VIETNAM = ZoneInfo("Asia/Ho_Chi_Minh")


def _minute(value: datetime) -> int:
    return int(value.timestamp() // 60)


def test_build_tariff_schedule_uses_database_price_for_complete_window() -> None:
    start = datetime(2026, 8, 24, 0, 0, tzinfo=VIETNAM)
    row = SimpleNamespace(
        day_of_week=start.weekday(),
        start_time=time(0, 0),
        end_time=time(6, 0),
        price_per_kwh=Decimal("1500"),
    )

    result = build_tariff_schedule(_minute(start), _minute(start) + 60, [row])

    assert result.provenance is EconomicInputProvenance.REAL
    assert len(result.windows) == 1
    assert result.windows[0].price_per_kwh == Decimal("1500")


def test_build_tariff_schedule_fills_database_gap_with_derived_rate() -> None:
    start = datetime(2026, 8, 24, 5, 30, tzinfo=VIETNAM)

    result = build_tariff_schedule(_minute(start), _minute(start) + 60, [])

    assert result.provenance is EconomicInputProvenance.DERIVED
    assert [window.price_per_kwh for window in result.windows] == [
        Decimal("1609"),
        Decimal("2887"),
    ]
