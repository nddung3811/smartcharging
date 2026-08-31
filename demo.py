"""Run a synthetic charging offer and confirmation without external services."""

from dataclasses import dataclass, replace
from math import isfinite
from typing import Literal


@dataclass(frozen=True)
class Request:
    energy_kwh: float
    minutes_until_deadline: float
    connector: str

    def __post_init__(self) -> None:
        if not isfinite(self.energy_kwh) or self.energy_kwh <= 0:
            raise ValueError("Energy must be positive and finite")
        if not isfinite(self.minutes_until_deadline) or self.minutes_until_deadline <= 0:
            raise ValueError("Deadline must be positive and finite")
        if not self.connector.strip():
            raise ValueError("Connector must be provided")


@dataclass(frozen=True)
class Station:
    name: str
    travel_minutes: float
    power_kw: float
    connector: str
    available: bool = True
    unit_price_vnd: int = 0

    def __post_init__(self) -> None:
        if not isfinite(self.travel_minutes) or self.travel_minutes < 0:
            raise ValueError("Travel time must be nonnegative and finite")
        if not isfinite(self.power_kw) or self.power_kw <= 0:
            raise ValueError("Station power must be positive and finite")
        if self.unit_price_vnd < 0:
            raise ValueError("Unit price must be nonnegative")


@dataclass(frozen=True)
class Offer:
    station_name: str
    total_minutes: float
    estimated_cost_vnd: float


def verified_minutes(request: Request, station: Station) -> float | None:
    if not station.available or station.connector != request.connector:
        return None
    minutes = station.travel_minutes + 60 * request.energy_kwh / station.power_kw
    return minutes if minutes <= request.minutes_until_deadline else None


def rank_offers(
    request: Request,
    stations: tuple[Station, ...],
    *,
    priority: Literal["fastest", "cheapest"] = "fastest",
) -> list[Offer]:
    feasible = [
        Offer(station.name, minutes, request.energy_kwh * station.unit_price_vnd)
        for station in stations
        if (minutes := verified_minutes(request, station)) is not None
    ]
    if priority == "cheapest":
        return sorted(
            feasible,
            key=lambda offer: (offer.estimated_cost_vnd, offer.total_minutes, offer.station_name),
        )
    return sorted(feasible, key=lambda offer: (offer.total_minutes, offer.station_name))


def find_offer(request: Request, stations: tuple[Station, ...]) -> str | None:
    offers = rank_offers(request, stations)
    return offers[0].station_name if offers else None


def confirm_offer(
    request: Request, offer: str, latest_stations: tuple[Station, ...], *, accepted: bool
) -> bool:
    return accepted and any(
        station.name == offer and verified_minutes(request, station) is not None
        for station in latest_stations
    )


if __name__ == "__main__":
    request = Request(energy_kwh=24, minutes_until_deadline=60, connector="CCS2")
    stations = (Station("A", 12, 50, "CCS2"), Station("B", 6, 22, "CCS2"))
    offer = find_offer(request, stations)
    print(f"Verified offer: {offer}")
    if offer is not None:
        latest_stations = (replace(stations[0], available=False), stations[1])
        confirmed = confirm_offer(request, offer, stations, accepted=True)
        confirmed_after_change = confirm_offer(
            request, offer, latest_stations, accepted=True
        )
        print(f"Confirmed with current data: {confirmed}")
        print(f"Confirmed after station becomes unavailable: {confirmed_after_change}")
