"""Core charging-network entities without simulator behavior."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.verified_charging.domain.recommendation import AcceptedPlan


class ConnectorType(StrEnum):
    """Connector vocabulary used by the M1 simulation."""

    CCS2 = "CCS2"
    CHADEMO = "CHADEMO"


class ChargerStatus(StrEnum):
    """Operational state of a charger in M1."""

    AVAILABLE = "AVAILABLE"
    FAULTED = "FAULTED"


@dataclass(slots=True)
class Charger:
    id: str
    connector_type: ConnectorType
    max_power_kw: float
    status: ChargerStatus = ChargerStatus.AVAILABLE

    def __post_init__(self) -> None:
        _require_non_empty(self.id, "charger id")
        if not _positive_finite(self.max_power_kw):
            raise ValueError("charger max_power_kw must be positive")


@dataclass(slots=True)
class Station:
    id: str
    site_power_cap_kw: float
    chargers: list[Charger]

    def __post_init__(self) -> None:
        _require_non_empty(self.id, "station id")
        if not _positive_finite(self.site_power_cap_kw):
            raise ValueError("station site_power_cap_kw must be positive")
        charger_ids = [charger.id for charger in self.chargers]
        if len(charger_ids) != len(set(charger_ids)):
            raise ValueError("station charger ids must be unique")


@dataclass(frozen=True, slots=True)
class EVRequest:
    id: str
    origin_id: str
    required_connector_type: ConnectorType
    required_energy_kwh: float
    max_charge_power_kw: float
    arrival_minute: int
    deadline_minute: int
    max_wait_minutes: int

    def __post_init__(self) -> None:
        _require_non_empty(self.id, "request id")
        _require_non_empty(self.origin_id, "request origin_id")
        if not _positive_finite(self.required_energy_kwh):
            raise ValueError("request required_energy_kwh must be positive")
        if not _positive_finite(self.max_charge_power_kw):
            raise ValueError("request max_charge_power_kw must be positive")
        if not _non_negative_int(self.arrival_minute):
            raise ValueError("request arrival_minute must not be negative")
        if not _non_negative_int(self.deadline_minute) or self.deadline_minute < self.arrival_minute:
            raise ValueError("request deadline_minute must not be before arrival_minute")
        if not _non_negative_int(self.max_wait_minutes):
            raise ValueError("request max_wait_minutes must not be negative")


@dataclass(slots=True)
class NetworkState:
    stations: dict[str, Station]
    current_minute: int
    active_requests: list[EVRequest] = field(default_factory=list)
    queued_requests: list[EVRequest] = field(default_factory=list)
    committed_plans: list[AcceptedPlan] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not _non_negative_int(self.current_minute):
            raise ValueError("network current_minute must not be negative")
        if any(station_id != station.id for station_id, station in self.stations.items()):
            raise ValueError("network station keys must match station ids")


def _require_non_empty(value: str, field_name: str) -> None:
    if not value:
        raise ValueError(f"{field_name} must not be empty")


def _positive_finite(value: object) -> bool:
    return (
        not isinstance(value, bool)
        and isinstance(value, int | float)
        and math.isfinite(value)
        and value > 0
    )


def _non_negative_int(value: object) -> bool:
    return not isinstance(value, bool) and isinstance(value, int) and value >= 0
