"""Bridge PostgreSQL tariffs and pricing into developer1's economic engine."""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.timezone import ensure_app_timezone
from src.db.models.electricity_tariff import ElectricityTariff
from src.db.models.pricing import PricingPolicy
from src.verified_charging.economics.models import (
    EconomicInputProvenance,
    TariffSchedule,
    TariffWindow,
)

OFF_PEAK_RATE = Decimal("1609")
NORMAL_RATE = Decimal("2887")
PEAK_RATE = Decimal("5025")
USER_ENERGY_RATE = Decimal("3858")


def _fallback_rate(moment: datetime) -> Decimal:
    local = ensure_app_timezone(moment)
    minute = local.hour * 60 + local.minute
    if minute < 6 * 60:
        return OFF_PEAK_RATE
    if minute < 17 * 60 + 30:
        return NORMAL_RATE
    if minute < 22 * 60 + 30:
        return PEAK_RATE
    return NORMAL_RATE


def energy_price_series(start_minute: int, end_minute: int) -> tuple[tuple[int, float], ...]:
    """Dãy mốc đổi giá điện trong một khoảng, để bộ giải xếp lịch theo tiền.

    Bộ giải cần biết giá tại từng phút mới tối ưu được chi phí, nhưng nạp cả
    nghìn phút thành nghìn dòng thì mô hình phình vô ích. Ở đây chỉ trả về các
    ĐIỂM ĐỔI GIÁ: giá giữ nguyên cho tới mốc kế tiếp, nên vài mốc là đủ mô tả
    trọn một ngày.

    Dùng cùng bậc giá EVN mà phần tính chi phí đang dùng, để con số bộ giải tối
    ưu và con số báo cho tài xế không lệch nhau.
    """

    if end_minute <= start_minute:
        return ()
    series: list[tuple[int, float]] = []
    previous: float | None = None
    for minute in range(start_minute, end_minute):
        rate = float(_fallback_rate(datetime.fromtimestamp(minute * 60, tz=UTC)))
        if previous is None or rate != previous:
            series.append((minute, rate))
            previous = rate
    return tuple(series)


def _matches(row: ElectricityTariff, moment: datetime) -> bool:
    local = ensure_app_timezone(moment)
    if row.day_of_week != local.weekday():
        return False
    clock = local.time().replace(tzinfo=None)
    if row.start_time < row.end_time:
        return row.start_time <= clock < row.end_time
    return clock >= row.start_time or clock < row.end_time


def build_tariff_schedule(
    start_minute: int,
    end_minute: int,
    rows: Iterable[ElectricityTariff],
) -> TariffSchedule:
    """Build complete absolute-minute windows, filling DB gaps conservatively."""
    if start_minute < 0 or end_minute <= start_minute:
        raise ValueError("economic interval must be non-empty and non-negative")
    tariff_rows = tuple(rows)
    minute_rates: list[tuple[int, Decimal, bool]] = []
    for minute in range(start_minute, end_minute):
        moment = datetime.fromtimestamp(minute * 60, tz=UTC)
        matches = [row for row in tariff_rows if _matches(row, moment)]
        if matches:
            selected = min(matches, key=lambda row: row.price_per_kwh)
            minute_rates.append((minute, Decimal(str(selected.price_per_kwh)), True))
        else:
            minute_rates.append((minute, _fallback_rate(moment), False))

    windows: list[TariffWindow] = []
    window_start, rate, _ = minute_rates[0]
    for minute, current_rate, _ in minute_rates[1:]:
        if current_rate != rate:
            windows.append(TariffWindow(window_start, minute, rate))
            window_start, rate = minute, current_rate
    windows.append(TariffWindow(window_start, end_minute, rate))
    provenance = (
        EconomicInputProvenance.REAL
        if all(from_database for _, _, from_database in minute_rates)
        else EconomicInputProvenance.DERIVED
    )
    return TariffSchedule("VND", tuple(windows), provenance)


class VerifiedEconomicsAdapter:
    """Read-only economic inputs for verified offers and user price estimates."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def tariffs_for(
        self,
        station_intervals: dict[uuid.UUID, tuple[int, int]],
    ) -> dict[str, TariffSchedule]:
        if not station_intervals:
            return {}
        earliest = datetime.fromtimestamp(min(start for start, _ in station_intervals.values()) * 60, tz=UTC)
        latest = datetime.fromtimestamp(max(end for _, end in station_intervals.values()) * 60, tz=UTC)
        result = await self.session.scalars(
            select(ElectricityTariff).where(
                ElectricityTariff.is_active.is_(True),
                ElectricityTariff.station_id.in_(tuple(station_intervals)),
                ElectricityTariff.effective_from < latest,
                or_(ElectricityTariff.effective_to.is_(None), ElectricityTariff.effective_to > earliest),
            )
        )
        by_station: dict[uuid.UUID, list[ElectricityTariff]] = {}
        for row in result.all():
            by_station.setdefault(row.station_id, []).append(row)
        return {
            str(station_id): build_tariff_schedule(start, end, by_station.get(station_id, ()))
            for station_id, (start, end) in station_intervals.items()
        }

    async def user_energy_fee(
        self,
        station_id: uuid.UUID,
        energy_kwh: Decimal,
        moment: datetime,
    ) -> tuple[Decimal, Decimal, str]:
        policy = await self.session.scalar(
            select(PricingPolicy)
            .where(
                PricingPolicy.is_active.is_(True),
                PricingPolicy.effective_from <= moment,
                or_(PricingPolicy.effective_to.is_(None), PricingPolicy.effective_to > moment),
                or_(PricingPolicy.station_id == station_id, PricingPolicy.station_id.is_(None)),
            )
            .order_by(PricingPolicy.station_id.desc().nulls_last(), PricingPolicy.version.desc())
            .limit(1)
        )
        rate = Decimal(str(policy.energy_rate_vnd_per_kwh)) if policy else USER_ENERGY_RATE
        currency = policy.currency if policy else "VND"
        fee = (energy_kwh * rate).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        return fee, rate, currency
