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


def find_offer(request: Request, stations: tuple[Station, ...]) -> str | None:
    feasible = (
        (minutes, station.name)
        for station in stations
        if (minutes := verified_minutes(request, station)) is not None
    )
    best = min(feasible, default=None)
    return best[1] if best is not None else None


def confirm_offer(
    request: Request, offer: str, latest_stations: tuple[Station, ...], *, accepted: bool
) -> bool:
    return accepted and any(
        station.name == offer and verified_minutes(request, station) is not None
        for station in latest_stations
    )

