"""Read-only economic scoring for existing canonical M3 charging slices."""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal
from math import isfinite

from src.verified_charging.economics.models import (
    CostComponentStatus,
    CostUnavailableReason,
    DemandChargeInput,
    EconomicInputProvenance,
    EnergyCostContribution,
    EnergyCostEvaluation,
    OperatingCostEvaluation,
    PeakPowerContribution,
    PeakPowerEvaluation,
    ScheduledPowerSlice,
    TariffSchedule,
    TariffWindow,
)

_MINUTES_PER_HOUR = Decimal(60)


def evaluate_operating_cost(
    charging_slices: Iterable[ScheduledPowerSlice],
    *,
    tariff: TariffSchedule | None,
    demand_charge: DemandChargeInput | None = None,
) -> OperatingCostEvaluation:
    """Score one existing station allocation without choosing or validating it."""
    slices = tuple(charging_slices)
    _validate_slices(slices)
    if tariff is not None and demand_charge is not None and tariff.currency != demand_charge.currency:
        raise ValueError("tariff and demand charge must use the same currency")

    energy = _evaluate_energy(slices, tariff)
    peak = _evaluate_peak(slices, demand_charge)
    provenance = _input_provenance(tariff, demand_charge)
    if energy.status is not CostComponentStatus.EVALUATED:
        return OperatingCostEvaluation(
            CostComponentStatus.UNAVAILABLE,
            None,
            None,
            energy,
            peak,
            provenance,
            CostUnavailableReason.ENERGY_COST_UNAVAILABLE,
        )

    total_cost = energy.total_cost
    if total_cost is None or energy.currency is None:
        raise RuntimeError("evaluated energy cost must contain a total and currency")
    if peak.contribution is not None:
        total_cost += peak.contribution.cost
    return OperatingCostEvaluation(
        CostComponentStatus.EVALUATED,
        total_cost,
        energy.currency,
        energy,
        peak,
        provenance,
        None,
    )


def _evaluate_energy(slices: tuple[ScheduledPowerSlice, ...], tariff: TariffSchedule | None) -> EnergyCostEvaluation:
    if tariff is None:
        return EnergyCostEvaluation(
            CostComponentStatus.UNAVAILABLE,
            None,
            None,
            None,
            None,
            (),
            CostUnavailableReason.TARIFF_NOT_SUPPLIED,
        )
    windows = tuple(sorted(tariff.windows, key=lambda item: (item.start_minute, item.end_minute)))
    contributions: list[EnergyCostContribution] = []
    for charging_slice in slices:
        split = _split_slice(charging_slice, windows)
        if split is None:
            return EnergyCostEvaluation(
                CostComponentStatus.UNAVAILABLE,
                None,
                None,
                tariff.currency,
                tariff.provenance,
                (),
                CostUnavailableReason.TARIFF_COVERAGE_GAP,
            )
        contributions.extend(split)
    total_energy = sum((item.energy_kwh for item in contributions), start=Decimal(0))
    total_cost = sum((item.cost for item in contributions), start=Decimal(0))
    return EnergyCostEvaluation(
        CostComponentStatus.EVALUATED,
        total_energy,
        total_cost,
        tariff.currency,
        tariff.provenance,
        tuple(contributions),
        None,
    )


def _split_slice(
    charging_slice: ScheduledPowerSlice,
    windows: tuple[TariffWindow, ...],
) -> tuple[EnergyCostContribution, ...] | None:
    cursor = charging_slice.start_minute
    power = Decimal(str(charging_slice.allocated_power_kw))
    contributions: list[EnergyCostContribution] = []
    while cursor < charging_slice.end_minute:
        window = next((item for item in windows if item.start_minute <= cursor < item.end_minute), None)
        if window is None:
            return None
        end = min(charging_slice.end_minute, window.end_minute)
        energy = power * Decimal(end - cursor) / _MINUTES_PER_HOUR
        contributions.append(
            EnergyCostContribution(
                charging_slice.request_id,
                charging_slice.station_id,
                charging_slice.charger_id,
                cursor,
                end,
                power,
                energy,
                window.price_per_kwh,
                energy * window.price_per_kwh,
            )
        )
        cursor = end
    return tuple(contributions)


def _evaluate_peak(
    slices: tuple[ScheduledPowerSlice, ...], demand_charge: DemandChargeInput | None
) -> PeakPowerEvaluation:
    breakpoints = sorted({point for item in slices for point in (item.start_minute, item.end_minute)})
    peak = max(
        (
            sum(
                (
                    Decimal(str(item.allocated_power_kw))
                    for item in slices
                    if item.start_minute <= point < item.end_minute
                ),
                start=Decimal(0),
            )
            for point in breakpoints[:-1]
        ),
        default=Decimal(0),
    )
    if demand_charge is None:
        return PeakPowerEvaluation(
            peak,
            CostComponentStatus.DISABLED,
            None,
            CostUnavailableReason.DEMAND_COEFFICIENT_NOT_SUPPLIED,
        )
    contribution = PeakPowerContribution(
        peak,
        demand_charge.coefficient_per_peak_kw,
        peak * demand_charge.coefficient_per_peak_kw,
        demand_charge.currency,
        demand_charge.provenance,
    )
    return PeakPowerEvaluation(peak, CostComponentStatus.EVALUATED, contribution, None)


def _validate_slices(slices: tuple[ScheduledPowerSlice, ...]) -> None:
    station_ids = {item.station_id for item in slices}
    if len(station_ids) > 1:
        raise ValueError("economic evaluation accepts slices for exactly one station")
    for item in slices:
        if not item.request_id or not item.station_id or not item.charger_id:
            raise ValueError("charging slice identifiers must not be empty")
        if item.start_minute < 0 or item.end_minute <= item.start_minute:
            raise ValueError("charging slice must be a non-empty non-negative interval")
        if not isfinite(item.allocated_power_kw) or item.allocated_power_kw < 0:
            raise ValueError("charging slice allocated_power_kw must be finite and non-negative")


def _input_provenance(
    tariff: TariffSchedule | None, demand_charge: DemandChargeInput | None
) -> tuple[EconomicInputProvenance, ...]:
    values = []
    if tariff is not None:
        values.append(tariff.provenance)
    if demand_charge is not None and demand_charge.provenance not in values:
        values.append(demand_charge.provenance)
    return tuple(values)
