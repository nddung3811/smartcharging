"""Frozen pure-Python inputs for the M2.2 scenario application service."""

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType


@dataclass(frozen=True, slots=True)
class ChargerInput:
    id: str
    connector_type: str
    max_power_kw: float
    status: str


@dataclass(frozen=True, slots=True)
class StationInput:
    id: str
    site_power_cap_kw: float
    chargers: tuple[ChargerInput, ...]


@dataclass(frozen=True, slots=True)
class EVRequestInput:
    id: str
    origin_id: str
    required_connector_type: str
    required_energy_kwh: float
    max_charge_power_kw: float
    arrival_minute: int
    deadline_minute: int
    max_wait_minutes: int


@dataclass(frozen=True, slots=True)
class ChargerFailureEventInput:
    station_id: str
    charger_id: str
    occurred_minute: int


@dataclass(frozen=True, slots=True)
class ScenarioInput:
    kind: str
    seed: int
    stations: tuple[StationInput, ...]
    travel_times: Mapping[str, Mapping[str, int]]
    workload: tuple[EVRequestInput, ...]
    charger_failure_events: tuple[ChargerFailureEventInput, ...]

    def __post_init__(self) -> None:
        copied_travel_times = {
            origin_id: MappingProxyType(dict(minutes_by_station))
            for origin_id, minutes_by_station in self.travel_times.items()
        }
        object.__setattr__(self, "travel_times", MappingProxyType(copied_travel_times))


@dataclass(frozen=True, slots=True)
class ScenarioRunInput:
    scenario: ScenarioInput
    policy: str
    k: int
    acceptance_probability: float


@dataclass(frozen=True, slots=True)
class ScenarioCompareInput:
    scenario: ScenarioInput
    k: int
    acceptance_probability: float
