from datetime import datetime
from decimal import Decimal

from src.optimization.energy import (
    battery_energy_kwh,
    final_soc,
    required_grid_energy_kwh,
    slot_grid_energy_kwh,
)
from src.optimization.exceptions import (
    ConstraintViolationError,
    InvalidOptimizationInputError,
    MissingTariffError,
)
from src.optimization.models import (
    ChargerCandidate,
    OptimizationRequest,
    OptimizationResult,
    TimeWindow,
)

ENERGY_TOLERANCE_KWH = Decimal("0.000001")
MONEY_TOLERANCE = Decimal("0.0001")


def validate_optimization_request(request: OptimizationRequest) -> None:
    battery_energy = battery_energy_kwh(
        request.battery_capacity_kwh,
        request.current_soc,
        request.target_soc,
    )
    required_grid_energy_kwh(battery_energy, request.charging_efficiency)
    if request.vehicle_max_power_kw <= 0:
        raise InvalidOptimizationInputError("vehicle_max_power_kw must be positive")
    if request.site_power_limit_kw <= 0:
        raise InvalidOptimizationInputError("site_power_limit_kw must be positive")
    if request.reserved_power_kw < 0:
        raise InvalidOptimizationInputError("reserved_power_kw cannot be negative")
    if request.reserved_power_kw >= request.site_power_limit_kw:
        raise InvalidOptimizationInputError("reserved power leaves no grid capacity")
    if request.departure_time <= request.earliest_start_time:
        raise InvalidOptimizationInputError(
            "departure_time must be after earliest_start_time",
            detail_code="charging_window_invalid",
        )
    if not request.chargers:
        raise InvalidOptimizationInputError(
            "at least one charger is required",
            detail_code="compatible_chargers_required",
        )
    _validate_timezone(request.earliest_start_time, "earliest_start_time")
    _validate_timezone(request.departure_time, "departure_time")

    for charger in request.chargers:
        if charger.max_power_kw <= 0:
            raise InvalidOptimizationInputError("charger max power must be positive")
        if not charger.connector_type:
            raise InvalidOptimizationInputError("charger connector_type is required")
        if charger.station_power_limit_kw <= 0:
            raise InvalidOptimizationInputError("station power limit must be positive")
        if charger.charger_power_limit_kw <= 0:
            raise InvalidOptimizationInputError("charger aggregate power limit must be positive")
        _validate_windows(charger.unavailable_windows, "charger unavailable")
    charger_ids = [charger.id for charger in request.chargers]
    if len(charger_ids) != len(set(charger_ids)):
        raise InvalidOptimizationInputError("charger ids must be unique")
    _validate_grouped_windows(
        request.grid_load_windows,
        "grid load",
        key=lambda window: window.station_id,
    )
    _validate_grouped_windows(
        request.charger_load_windows,
        "charger load",
        key=lambda window: window.charger_id,
    )
    _validate_windows(request.tariff_windows, "tariff")
    for window in request.grid_load_windows:
        if window.base_load_kw < 0 or window.committed_ev_load_kw < 0:
            raise InvalidOptimizationInputError("grid loads cannot be negative")
    for window in request.tariff_windows:
        if window.price_per_kwh < 0:
            raise InvalidOptimizationInputError("tariff price cannot be negative")
    if request.default_price_per_kwh is not None and request.default_price_per_kwh < 0:
        raise InvalidOptimizationInputError("default tariff cannot be negative")


def compatible_chargers(request: OptimizationRequest) -> list[ChargerCandidate]:
    return [
        charger
        for charger in request.chargers
        if charger.is_enabled
        and charger.is_available
        and (
            not request.required_connector_types
            or charger.connector_type in request.required_connector_types
        )
    ]


def effective_charging_power_kw(
    request: OptimizationRequest,
    charger: ChargerCandidate,
) -> Decimal:
    return min(request.vehicle_max_power_kw, charger.max_power_kw)


def remaining_grid_power_kw(
    request: OptimizationRequest,
    charger: ChargerCandidate,
    start: datetime,
    end: datetime,
) -> Decimal:
    matching = [
        window
        for window in request.grid_load_windows
        if window.covers(start, end) and window.station_id == charger.station_id
    ]
    if len(matching) > 1:
        raise InvalidOptimizationInputError("multiple grid windows cover the same slot")
    if not matching and any(
        window.station_id == charger.station_id and window.overlaps(start, end)
        for window in request.grid_load_windows
    ):
        raise InvalidOptimizationInputError(
            "grid window boundary cuts through a charging slot"
        )
    base_load = matching[0].base_load_kw if matching else Decimal("0")
    committed_ev = (
        matching[0].committed_ev_load_kw if matching else Decimal("0")
    )
    remaining = (
        charger.station_power_limit_kw
        - charger.station_reserved_power_kw
        - base_load
        - committed_ev
    )
    charger_windows = [
        window
        for window in request.charger_load_windows
        if window.charger_id == charger.charger_id and window.covers(start, end)
    ]
    if len(charger_windows) > 1:
        raise InvalidOptimizationInputError("multiple charger windows cover the same slot")
    committed_charger = (
        charger_windows[0].committed_power_kw if charger_windows else Decimal("0")
    )
    charger_remaining = charger.charger_power_limit_kw - committed_charger
    return max(Decimal("0"), min(remaining, charger_remaining))


def electricity_price(
    request: OptimizationRequest,
    start: datetime,
    end: datetime,
) -> Decimal:
    matching = [
        window for window in request.tariff_windows if window.covers(start, end)
    ]
    if len(matching) > 1:
        raise InvalidOptimizationInputError("multiple tariffs cover the same slot")
    if not matching and any(
        window.overlaps(start, end) for window in request.tariff_windows
    ):
        raise InvalidOptimizationInputError(
            "tariff window boundary cuts through a charging slot"
        )
    if matching:
        return matching[0].price_per_kwh
    if request.default_price_per_kwh is not None:
        return request.default_price_per_kwh
    raise MissingTariffError(f"No tariff covers slot {start.isoformat()} - {end.isoformat()}")


def validate_optimization_result(
    request: OptimizationRequest,
    result: OptimizationResult,
) -> None:
    if result.request_id != request.request_id:
        raise ConstraintViolationError("result request_id does not match input")
    charger = next(
        (item for item in compatible_chargers(request) if item.id == result.connector_id),
        None,
    )
    if charger is None:
        raise ConstraintViolationError("selected charger is not compatible")
    if result.charger_id != charger.charger_id or result.station_id != charger.station_id:
        raise ConstraintViolationError("selected station/charger is inconsistent")
    if not result.slots:
        raise ConstraintViolationError("schedule must contain at least one slot")

    ordered_slots = sorted(result.slots, key=lambda item: item.start)
    if result.planned_start_time != ordered_slots[0].start:
        raise ConstraintViolationError("planned_start_time is inconsistent")
    if request.charge_immediately:
        if result.planned_end_time != ordered_slots[-1].end:
            raise ConstraintViolationError("planned_end_time is inconsistent")
    elif result.planned_end_time != request.departure_time:
        raise ConstraintViolationError("deadline schedule must end at departure_time")
    if ordered_slots[-1].end > result.planned_end_time:
        raise ConstraintViolationError("slot ends after the schedule")

    maximum_power = effective_charging_power_kw(request, charger)
    total_energy = Decimal("0")
    total_cost = Decimal("0")
    previous_end = None
    for slot in ordered_slots:
        if slot.start < request.earliest_start_time or slot.end > request.departure_time:
            raise ConstraintViolationError("slot is outside the charging window")
        if previous_end is not None and slot.start < previous_end:
            raise ConstraintViolationError("planned slots overlap")
        previous_end = slot.end
        if not charger.is_available_for(slot.start, slot.end):
            raise ConstraintViolationError("charger is unavailable during a slot")
        if slot.planned_power_kw <= 0 or slot.planned_power_kw > maximum_power:
            raise ConstraintViolationError("slot exceeds effective charging power")
        grid_power = remaining_grid_power_kw(request, charger, slot.start, slot.end)
        if slot.planned_power_kw > grid_power:
            raise ConstraintViolationError("slot exceeds remaining grid power")
        calculated_energy = slot_grid_energy_kwh(
            slot.planned_power_kw, slot.start, slot.end
        )
        if abs(calculated_energy - slot.planned_energy_kwh) > ENERGY_TOLERANCE_KWH:
            raise ConstraintViolationError("slot energy is inconsistent with power")
        price = electricity_price(request, slot.start, slot.end)
        if price != slot.electricity_price:
            raise ConstraintViolationError("slot tariff is inconsistent")
        calculated_cost = calculated_energy * price
        if abs(calculated_cost - slot.estimated_cost) > MONEY_TOLERANCE:
            raise ConstraintViolationError("slot cost is inconsistent")
        total_energy += calculated_energy
        total_cost += calculated_cost

    required = required_grid_energy_kwh(
        battery_energy_kwh(
            request.battery_capacity_kwh,
            request.current_soc,
            request.target_soc,
        ),
        request.charging_efficiency,
    )
    is_partial = total_energy + ENERGY_TOLERANCE_KWH < required
    if is_partial and not request.allow_partial_fulfillment:
        raise ConstraintViolationError("schedule does not deliver enough energy")
    if total_energy - ENERGY_TOLERANCE_KWH > required:
        raise ConstraintViolationError("schedule allocates more energy than requested")
    if abs(total_energy - result.allocated_grid_energy_kwh) > ENERGY_TOLERANCE_KWH:
        raise ConstraintViolationError("result allocated energy is inconsistent")
    if abs(required - result.required_grid_energy_kwh) > ENERGY_TOLERANCE_KWH:
        raise ConstraintViolationError("result required energy is inconsistent")
    calculated_soc = final_soc(
        request.battery_capacity_kwh,
        request.current_soc,
        total_energy,
        request.charging_efficiency,
    )
    if (
        calculated_soc + ENERGY_TOLERANCE_KWH < request.target_soc
        and not request.allow_partial_fulfillment
    ):
        raise ConstraintViolationError("schedule does not reach target SOC")
    if result.is_partial_fulfillment != is_partial:
        raise ConstraintViolationError("partial fulfillment flag is inconsistent")
    if abs(calculated_soc - result.expected_final_soc) > ENERGY_TOLERANCE_KWH:
        raise ConstraintViolationError("result final SOC is inconsistent")
    if abs(total_cost - result.expected_cost) > MONEY_TOLERANCE:
        raise ConstraintViolationError("result expected cost is inconsistent")


def _validate_windows(windows: tuple[TimeWindow, ...], label: str) -> None:
    ordered = sorted(windows, key=lambda item: item.start)
    for window in ordered:
        _validate_timezone(window.start, f"{label} start")
        _validate_timezone(window.end, f"{label} end")
        if window.end <= window.start:
            raise InvalidOptimizationInputError(f"{label} window is invalid")
    for previous, current in zip(ordered, ordered[1:]):
        if current.start < previous.end:
            raise InvalidOptimizationInputError(f"{label} windows overlap")


def _validate_grouped_windows(windows, label: str, *, key) -> None:
    groups: dict[object, list[TimeWindow]] = {}
    for window in windows:
        groups.setdefault(key(window), []).append(window)
    for group_windows in groups.values():
        _validate_windows(tuple(group_windows), label)


def _validate_timezone(value: datetime, label: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise InvalidOptimizationInputError(f"{label} must be timezone-aware")
