"""Scenario configuration and simulation travel-time contracts."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType

from src.domain.charging import EVRequest, Station


class ScenarioKind(StrEnum):
    NORMAL_DEMAND = "NORMAL_DEMAND"
    UNEVEN_DEMAND = "UNEVEN_DEMAND"
    CHARGER_FAILURE = "CHARGER_FAILURE"


@dataclass(frozen=True, slots=True)
class TravelTimeMatrix:
    minutes_by_origin: Mapping[str, Mapping[str, int]]

    def __post_init__(self) -> None:
        normalized: dict[str, Mapping[str, int]] = {}
        for origin_id, station_minutes in self.minutes_by_origin.items():
            _require_non_empty(origin_id, "travel-time origin_id")
            if not station_minutes:
                raise ValueError("travel-time station mapping must not be empty")
            copied_minutes: dict[str, int] = {}
            for station_id, minutes in station_minutes.items():
                _require_non_empty(station_id, "travel-time station_id")
                if minutes < 0:
                    raise ValueError("travel minutes must not be negative")
                copied_minutes[station_id] = minutes
            normalized[origin_id] = MappingProxyType(copied_minutes)
        if not normalized:
            raise ValueError("travel-time matrix must not be empty")
        object.__setattr__(self, "minutes_by_origin", MappingProxyType(normalized))

    def minutes_between(self, origin_id: str, station_id: str) -> int:
        return self.minutes_by_origin[origin_id][station_id]


@dataclass(frozen=True, slots=True)
class ChargerFailureEvent:
    station_id: str
    charger_id: str
    occurred_minute: int

    def __post_init__(self) -> None:
        _require_non_empty(self.station_id, "failure event station_id")
        _require_non_empty(self.charger_id, "failure event charger_id")
        if self.occurred_minute < 0:
            raise ValueError("failure event occurred_minute must not be negative")


@dataclass(slots=True)
class ScenarioConfig:
    kind: ScenarioKind
    seed: int
    stations: tuple[Station, ...]
    travel_time_matrix: TravelTimeMatrix
    workload: tuple[EVRequest, ...]
    charger_failure_events: tuple[ChargerFailureEvent, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        station_ids = [station.id for station in self.stations]
        if not station_ids:
            raise ValueError("scenario config must contain at least one station")
        if len(station_ids) != len(set(station_ids)):
            raise ValueError("scenario station ids must be unique")
        request_ids = [request.id for request in self.workload]
        if len(request_ids) != len(set(request_ids)):
            raise ValueError("scenario request ids must be unique")
        matrix_origins = self.travel_time_matrix.minutes_by_origin
        workload_origins = {request.origin_id for request in self.workload}
        missing_origins = workload_origins.difference(matrix_origins)
        if missing_origins:
            raise ValueError("scenario workload origins must exist in the travel-time matrix")
        station_id_set = set(station_ids)
        for station_minutes in matrix_origins.values():
            if not station_id_set.issubset(station_minutes):
                raise ValueError("travel-time matrix must include every station")
        if self.kind is not ScenarioKind.CHARGER_FAILURE and self.charger_failure_events:
            raise ValueError("only charger-failure scenarios may contain failure events")
        if self.kind is ScenarioKind.CHARGER_FAILURE and not self.charger_failure_events:
            raise ValueError("charger-failure scenarios must contain a failure event")
        chargers_by_station = {station.id: {charger.id for charger in station.chargers} for station in self.stations}
        for event in self.charger_failure_events:
            station_chargers = chargers_by_station.get(event.station_id)
            if station_chargers is None:
                raise ValueError("failure event station_id must exist in the scenario")
            if event.charger_id not in station_chargers:
                raise ValueError("failure event charger_id must exist at its station")


def _require_non_empty(value: str, field_name: str) -> None:
    if not value:
        raise ValueError(f"{field_name} must not be empty")
