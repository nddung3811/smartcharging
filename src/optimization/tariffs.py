from datetime import datetime, time, timedelta
from decimal import Decimal

from src.core.timezone import APP_TIMEZONE, ensure_app_timezone
from src.optimization.models import TariffWindow

OFF_PEAK_RATE = Decimal("1609")
NORMAL_RATE = Decimal("2887")
PEAK_RATE = Decimal("5025")
USER_ENERGY_RATE = Decimal("3858")


def business_tariff_windows(start: datetime, end: datetime) -> tuple[TariffWindow, ...]:
    """Expand the operator's daily TOU tariff over an aware request window."""

    local_start = ensure_app_timezone(start)
    local_end = ensure_app_timezone(end)
    windows: list[TariffWindow] = []
    day = local_start.date()
    while day <= local_end.date():
        midnight = datetime.combine(day, time.min, tzinfo=APP_TIMEZONE)
        boundaries = (
            (midnight, midnight.replace(hour=6), OFF_PEAK_RATE),
            (midnight.replace(hour=6), midnight.replace(hour=17, minute=30), NORMAL_RATE),
            (midnight.replace(hour=17, minute=30), midnight.replace(hour=22, minute=30), PEAK_RATE),
            (midnight.replace(hour=22, minute=30), midnight + timedelta(days=1), NORMAL_RATE),
        )
        for window_start, window_end, rate in boundaries:
            clipped_start = max(local_start, window_start)
            clipped_end = min(local_end, window_end)
            if clipped_start < clipped_end:
                windows.append(TariffWindow(clipped_start, clipped_end, rate))
        day += timedelta(days=1)
    return tuple(windows)


__all__ = [
    "NORMAL_RATE",
    "OFF_PEAK_RATE",
    "PEAK_RATE",
    "USER_ENERGY_RATE",
    "business_tariff_windows",
]
