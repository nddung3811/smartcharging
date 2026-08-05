from datetime import datetime
from decimal import Decimal

from src.optimization.exceptions import InvalidOptimizationInputError

HOURS_IN_MICROSECONDS = Decimal("3600000000")


def battery_energy_kwh(
    battery_capacity_kwh: Decimal,
    current_soc: Decimal,
    target_soc: Decimal,
) -> Decimal:
    """Năng lượng thực tế cần đi vào pin xe."""

    if battery_capacity_kwh <= 0:
        raise InvalidOptimizationInputError("battery_capacity_kwh must be positive")
    if not Decimal("0") <= current_soc < target_soc <= Decimal("100"):
        raise InvalidOptimizationInputError("SOC values must satisfy 0 <= current < target <= 100")
    return battery_capacity_kwh * (target_soc - current_soc) / Decimal("100")


def required_grid_energy_kwh(
    battery_energy: Decimal,
    charging_efficiency: Decimal,
) -> Decimal:
    """Năng lượng lưới cần cấp, đã tính tổn hao sạc."""

    if battery_energy <= 0:
        raise InvalidOptimizationInputError("battery_energy must be positive")
    if not Decimal("0") < charging_efficiency <= Decimal("1"):
        raise InvalidOptimizationInputError("charging_efficiency must be in (0, 1]")
    return battery_energy / charging_efficiency


def duration_hours(start: datetime, end: datetime) -> Decimal:
    if end <= start:
        raise InvalidOptimizationInputError("end must be after start")
    delta = end - start
    microseconds = (
        Decimal(delta.days) * Decimal("86400000000")
        + Decimal(delta.seconds) * Decimal("1000000")
        + Decimal(delta.microseconds)
    )
    return microseconds / HOURS_IN_MICROSECONDS


def slot_grid_energy_kwh(
    planned_power_kw: Decimal,
    start: datetime,
    end: datetime,
) -> Decimal:
    """Năng lượng lưới của slot = công suất × thời lượng giờ."""

    if planned_power_kw < 0:
        raise InvalidOptimizationInputError("planned_power_kw cannot be negative")
    return planned_power_kw * duration_hours(start, end)


def final_soc(
    battery_capacity_kwh: Decimal,
    current_soc: Decimal,
    allocated_grid_energy_kwh: Decimal,
    charging_efficiency: Decimal,
) -> Decimal:
    if battery_capacity_kwh <= 0:
        raise InvalidOptimizationInputError("battery_capacity_kwh must be positive")
    battery_gain = allocated_grid_energy_kwh * charging_efficiency
    return min(
        Decimal("100"),
        current_soc + battery_gain / battery_capacity_kwh * Decimal("100"),
    )
