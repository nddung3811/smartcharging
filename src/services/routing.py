import math
from dataclasses import dataclass
from decimal import Decimal

import httpx

from src.core.config import settings

MAPBOX_MAX_COORDINATES = 25
MAPBOX_REQUEST_ATTEMPTS = 2


@dataclass(frozen=True)
class RouteMetric:
    distance_km: Decimal
    duration_minutes: Decimal
    source: str


def haversine_km(lat1: Decimal, lon1: Decimal, lat2: Decimal, lon2: Decimal) -> Decimal:
    radius_km = 6371.0088
    phi1, phi2 = math.radians(float(lat1)), math.radians(float(lat2))
    dphi = math.radians(float(lat2 - lat1))
    dlambda = math.radians(float(lon2 - lon1))
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return Decimal(str(radius_km * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))))


class RoutingService:
    """Mapbox Matrix adapter with a clearly labelled straight-line fallback."""

    async def matrix(
        self,
        origin: tuple[Decimal, Decimal],
        destinations: list[tuple[Decimal, Decimal]],
    ) -> list[RouteMetric]:
        if not destinations:
            return []

        results: list[RouteMetric] = []
        async with httpx.AsyncClient(timeout=settings.routing_timeout_seconds) as client:
            for offset in range(0, len(destinations), MAPBOX_MAX_COORDINATES - 1):
                batch = destinations[offset : offset + MAPBOX_MAX_COORDINATES - 1]
                results.extend(await self._matrix_batch(client, origin, batch))
        return results

    async def _matrix_batch(
        self,
        client: httpx.AsyncClient,
        origin: tuple[Decimal, Decimal],
        destinations: list[tuple[Decimal, Decimal]],
    ) -> list[RouteMetric]:
        coordinates = [origin, *destinations]
        encoded = ";".join(f"{lon},{lat}" for lat, lon in coordinates)
        destination_indexes = ";".join(str(index) for index in range(1, len(coordinates)))
        url = f"{settings.mapbox_api_base_url.rstrip('/')}/directions-matrix/v1/mapbox/driving/{encoded}"
        params = {
            "annotations": "distance,duration",
            "access_token": settings.mapbox_api_key.get_secret_value(),
        }
        # Mapbox requires at least two matrix elements. A filtered 1×1 request
        # is rejected, so use the full 2×2 matrix for one destination.
        filtered = len(destinations) > 1
        if filtered:
            params.update(sources="0", destinations=destination_indexes)
        for _attempt in range(MAPBOX_REQUEST_ATTEMPTS):
            try:
                response = await client.get(url, params=params)
                response.raise_for_status()
                data = response.json()
                distances = data["distances"][0] if filtered else data["distances"][0][1:]
                durations = data["durations"][0] if filtered else data["durations"][0][1:]
                if len(distances) != len(destinations) or len(durations) != len(destinations):
                    raise ValueError("Mapbox returned an incomplete matrix")
                return [
                    (
                        RouteMetric(
                            distance_km=Decimal(str(distance)) / Decimal("1000"),
                            duration_minutes=Decimal(str(duration)) / Decimal("60"),
                            source="mapbox_driving",
                        )
                        if distance is not None and duration is not None
                        else _straight_line_metric(origin, destination)
                    )
                    for destination, distance, duration in zip(
                        destinations, distances, durations, strict=True
                    )
                ]
            except (httpx.HTTPError, KeyError, TypeError, ValueError):
                continue
        return [_straight_line_metric(origin, destination) for destination in destinations]


def _straight_line_metric(origin: tuple[Decimal, Decimal], destination: tuple[Decimal, Decimal]) -> RouteMetric:
    distance = haversine_km(origin[0], origin[1], destination[0], destination[1])
    return RouteMetric(
        distance_km=distance,
        duration_minutes=distance / Decimal("30") * Decimal("60"),
        source="straight_line_estimate",
    )
