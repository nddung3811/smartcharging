import uuid
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class TimeWindow:
    start: datetime
    end: datetime

    def overlaps(self, start: datetime, end: datetime) -> bool:
        return self.start < end and self.end > start

    def covers(self, start: datetime, end: datetime) -> bool:
        return self.start <= start and self.end >= end


@dataclass(frozen=True, slots=True)
class ChargerCandidate:
    id: uuid.UUID  # connector id
    charger_id: uuid.UUID
    station_id: uuid.UUID
    max_power_kw: Decimal
    connector_type: str
    is_enabled: bool = True
    is_available: bool = True
    unavailable_windows: tuple[TimeWindow, ...] = ()
    station_power_limit_kw: Decimal = Decimal("0")
    station_reserved_power_kw: Decimal = Decimal("0")
    charger_power_limit_kw: Decimal = Decimal("0")
    route_distance_km: Decimal | None = None
    route_duration_minutes: Decimal | None = None
    route_source: str | None = None
    preferred_station: bool = False
    earliest_arrival_time: datetime | None = None

    def is_available_for(self, start: datetime, end: datetime) -> bool:
        return self.is_enabled and self.is_available and not any(
            window.overlaps(start, end) for window in self.unavailable_windows
        )


@dataclass(frozen=True, slots=True)
class GridLoadWindow(TimeWindow):
    base_load_kw: Decimal
    committed_ev_load_kw: Decimal = Decimal("0")
    station_id: uuid.UUID | None = None


@dataclass(frozen=True, slots=True)
class TariffWindow(TimeWindow):
    price_per_kwh: Decimal


@dataclass(frozen=True, slots=True)
class ChargerLoadWindow(TimeWindow):
    charger_id: uuid.UUID
    committed_power_kw: Decimal = Decimal("0")


@dataclass(frozen=True, slots=True)
class OptimizationRequest:
    request_id: uuid.UUID
    battery_capacity_kwh: Decimal
    current_soc: Decimal
    target_soc: Decimal
    charging_efficiency: Decimal
    vehicle_max_power_kw: Decimal
    earliest_start_time: datetime
    departure_time: datetime
    site_power_limit_kw: Decimal
    reserved_power_kw: Decimal = Decimal("0")
    required_connector_types: frozenset[str] = field(default_factory=frozenset)
    chargers: tuple[ChargerCandidate, ...] = ()
    grid_load_windows: tuple[GridLoadWindow, ...] = ()
    charger_load_windows: tuple[ChargerLoadWindow, ...] = ()
    tariff_windows: tuple[TariffWindow, ...] = ()
    default_price_per_kwh: Decimal | None = None
    charge_immediately: bool = False
    deadline_urgent: bool = False
    allow_partial_fulfillment: bool = True
    radius_fallback_used: bool = False


@dataclass(frozen=True, slots=True)
class CandidateInterval:
    start: datetime
    end: datetime
    available_grid_power_kw: Decimal
    electricity_price: Decimal


@dataclass(frozen=True, slots=True)
class PlannedSlot:
    start: datetime
    end: datetime
    planned_power_kw: Decimal
    planned_energy_kwh: Decimal
    electricity_price: Decimal
    estimated_cost: Decimal


@dataclass(frozen=True, slots=True)
class OptimizationResult:
    request_id: uuid.UUID
    charger_id: uuid.UUID
    station_id: uuid.UUID
    connector_id: uuid.UUID
    planned_start_time: datetime
    planned_end_time: datetime
    required_grid_energy_kwh: Decimal
    allocated_grid_energy_kwh: Decimal
    expected_final_soc: Decimal
    expected_cost: Decimal
    slots: tuple[PlannedSlot, ...]
    route_distance_km: Decimal | None = None
    route_duration_minutes: Decimal | None = None
    route_source: str | None = None
    is_partial_fulfillment: bool = False
    suitability_score: Decimal | None = None
    method: str = "heuristic_cheapest_first"
