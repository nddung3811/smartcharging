"""Run a synthetic charging offer and confirmation without external services."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Request:
    energy_kwh: float
    minutes_until_deadline: float
    connector: str


@dataclass(frozen=True)
class Station:
    name: str
    travel_minutes: float
    power_kw: float
    connector: str
    available: bool = True


def verified_minutes(request: Request, station: Station) -> float | None:
    if not station.available or station.connector != request.connector:
        return None
    minutes = station.travel_minutes + 60 * request.energy_kwh / station.power_kw
    return minutes if minutes <= request.minutes_until_deadline else None

