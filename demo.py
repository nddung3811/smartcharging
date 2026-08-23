"""Run a synthetic charging offer and confirmation without external services."""

from dataclasses import dataclass, replace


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
