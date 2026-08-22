"""Small OSRM-compatible road-routing boundary for location discovery."""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlencode
from urllib.request import urlopen


class RoutingError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class RoadRoute:
    station_id: str
    road_distance_km: float
    travel_time_min: int
    routing_source: str

    def __post_init__(self) -> None:
        if not self.station_id or not self.routing_source:
            raise ValueError("road route identity and source must not be empty")
        if (
            isinstance(self.road_distance_km, bool)
            or not isinstance(self.road_distance_km, int | float)
            or not math.isfinite(self.road_distance_km)
            or self.road_distance_km < 0
        ):
            raise ValueError("road distance must be finite and non-negative")
        if (
            isinstance(self.travel_time_min, bool)
            or not isinstance(self.travel_time_min, int)
            or self.travel_time_min < 0
        ):
            raise ValueError("road travel time must be a non-negative integer")


class RoadRoutingProvider(Protocol):
    def route_table(self, latitude: float, longitude: float, destinations: tuple[tuple[str, float, float], ...]) -> tuple[RoadRoute, ...]: ...


class OSRMTableRoutingProvider:
    def __init__(self, base_url: str, *, profile: str = "driving", timeout_seconds: float = 10.0) -> None:
        self._base_url, self._profile, self._timeout = base_url.rstrip("/"), profile, timeout_seconds

    def route_table(self, latitude: float, longitude: float, destinations: tuple[tuple[str, float, float], ...]) -> tuple[RoadRoute, ...]:
        if not destinations:
            return ()
        coordinates = ";".join([f"{longitude},{latitude}", *(f"{lng},{lat}" for _, lat, lng in destinations)])
        destination_indexes = ";".join(str(index) for index in range(1, len(destinations) + 1))
        url = f"{self._base_url}/table/v1/{self._profile}/{coordinates}?{urlencode({'sources': '0', 'destinations': destination_indexes, 'annotations': 'distance,duration'})}"
        try:
            with urlopen(url, timeout=self._timeout) as response:  # noqa: S310 -- URL is configured application infrastructure.
                payload = json.loads(response.read())
        except OSError as error:
            raise RoutingError("OSRM table request failed") from error
        durations, distances = payload.get("durations"), payload.get("distances")
        if payload.get("code") != "Ok" or not isinstance(durations, list) or not isinstance(distances, list):
            raise RoutingError(f"OSRM table response invalid: {payload.get('code', 'unknown')}")
        if len(durations) != 1 or len(distances) != 1 or len(durations[0]) != len(destinations):
            raise RoutingError("OSRM table response does not cover every candidate")
        routes: list[RoadRoute] = []
        for (station_id, _, _), duration, distance in zip(destinations, durations[0], distances[0], strict=True):
            if duration is None or distance is None or not math.isfinite(float(duration)) or not math.isfinite(float(distance)):
                raise RoutingError(f"OSRM route is unavailable for {station_id}")
            routes.append(RoadRoute(station_id, round(float(distance) / 1000, 3), max(1, math.ceil(float(duration) / 60)), "OSRM_TABLE"))
        return tuple(routes)
