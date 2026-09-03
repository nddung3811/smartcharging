from datetime import datetime
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

from src.db.models.charging_session import ChargingSession


def billable_minutes(completed_at: datetime | None, moment: datetime) -> int:
    if completed_at is None or moment <= completed_at:
        return 0
    seconds = Decimal(str((moment - completed_at).total_seconds()))
    return int((seconds / Decimal("60")).to_integral_value(rounding=ROUND_CEILING))


def idle_fee_vnd(minutes: int, tiers: list[dict]) -> Decimal:
    total = Decimal("0")
    for tier in tiers:
        start = int(tier["from_minute"])
        end = tier.get("to_minute")
        if minutes < start:
            continue
        count = minutes - start + 1 if end is None else min(minutes, int(end)) - start + 1
        total += Decimal(max(0, count)) * Decimal(str(tier["rate_vnd_per_minute"]))
    return total


class BillingService:
    @staticmethod
    def calculate(session: ChargingSession, moment: datetime) -> tuple[Decimal, Decimal, Decimal]:
        rate = Decimal(str(session.pricing_snapshot["energy_rate_vnd_per_kwh"]))
        energy = (session.delivered_energy_kwh * rate).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        idle_enabled = session.pricing_snapshot.get("idle_fee_enabled", True)
        idle = idle_fee_vnd(
            billable_minutes(
                session.charging_completed_at
                if idle_enabled
                and (session.current_soc or Decimal("0")) >= Decimal("100")
                else None,
                moment,
            ),
            session.pricing_snapshot["idle_fee_tiers"],
        )
        return energy, idle, energy + idle
