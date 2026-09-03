"""Core charging-network entities without simulator behavior."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum


class ConnectorType(StrEnum):
    """Connector vocabulary used by the verified charging engine."""

    TYPE_2 = "TYPE_2"
    CCS2 = "CCS2"
    CHADEMO = "CHADEMO"


class ChargerStatus(StrEnum):
    """Operational state of a charger."""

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
