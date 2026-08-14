"""Frozen pure-Python inputs for the M2.3 recommendation application service."""

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType


@dataclass(frozen=True, slots=True)
class RecommendationChargerInput:
    id: str
    connector_type: str
    max_power_kw: float
    status: str


@dataclass(frozen=True, slots=True)
class RecommendationStationInput:
    id: str
    site_power_cap_kw: float
    chargers: tuple[RecommendationChargerInput, ...]


@dataclass(frozen=True, slots=True)
class CommittedPlanInput:
    request_id: str
    station_id: str
    charger_id: str
    start_minute: int
    end_minute: int
    allocated_power_kw: float


@dataclass(frozen=True, slots=True)
class RecommendationEVRequestInput:
    id: str
    origin_id: str
    required_connector_type: str
    required_energy_kwh: float
    max_charge_power_kw: float
    arrival_minute: int
    deadline_minute: int
    max_wait_minutes: int


@dataclass(frozen=True, slots=True)
class RecommendationSnapshotInput:
    current_minute: int
    stations: tuple[RecommendationStationInput, ...]
    committed_plans: tuple[CommittedPlanInput, ...]


@dataclass(frozen=True, slots=True)
class RecommendationRequestInput:
    network_snapshot: RecommendationSnapshotInput
    request: RecommendationEVRequestInput
    travel_times: Mapping[str, Mapping[str, int]]
    policy: str
    k: int

    def __post_init__(self) -> None:
        copied_travel_times = {
            origin_id: MappingProxyType(dict(minutes_by_station))
            for origin_id, minutes_by_station in self.travel_times.items()
        }
        object.__setattr__(self, "travel_times", MappingProxyType(copied_travel_times))
