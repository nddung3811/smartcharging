"""Small OSRM-compatible road-routing boundary for location discovery."""

from __future__ import annotations

import json
import logging
import math
import os
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from threading import RLock
from time import monotonic
from typing import Protocol
from urllib.parse import urlencode
from urllib.request import urlopen

LOGGER = logging.getLogger(__name__)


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
    def route_table(
        self, latitude: float, longitude: float, destinations: tuple[tuple[str, float, float], ...]
    ) -> tuple[RoadRoute, ...]: ...


@dataclass(frozen=True, slots=True)
class RoutingCacheSettings:
    """Bounded cache settings for authoritative OSRM Table responses only."""

    enabled: bool = True
    ttl_seconds: float = 30.0
    max_entries: int = 256
    origin_precision: int = 4

    def __post_init__(self) -> None:
        if self.ttl_seconds <= 0:
            raise ValueError("routing cache TTL must be positive")
        if self.max_entries <= 0:
            raise ValueError("routing cache max entries must be positive")
        if not 0 <= self.origin_precision <= 8:
            raise ValueError("routing cache origin precision must be between 0 and 8")

    @classmethod
    def from_environment(cls) -> RoutingCacheSettings:
        return cls(
            enabled=os.getenv("P036_ROUTING_CACHE_ENABLED", "true").strip().lower() not in {"0", "false", "no", "off"},
            ttl_seconds=float(os.getenv("P036_ROUTING_CACHE_TTL_SECONDS", "30")),
            max_entries=int(os.getenv("P036_ROUTING_CACHE_MAX_ENTRIES", "256")),
            origin_precision=int(os.getenv("P036_ROUTING_CACHE_ORIGIN_PRECISION", "4")),
        )


class OSRMTableRoutingProvider:
    """OSRM Table routing with a small in-process cache of OSRM evidence.

    Haversine filtering stays outside this boundary. Every cached item is the
    original OSRM Table result, never an estimated route or a fallback.
    """

    def __init__(
        self,
        base_url: str,
        *,
        profile: str = "driving",
        timeout_seconds: float = 10.0,
        cache_settings: RoutingCacheSettings | None = None,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        self._base_url, self._profile, self._timeout = base_url.rstrip("/"), profile, timeout_seconds
        self._cache_settings = cache_settings or RoutingCacheSettings()
        self._clock = clock
        self._cache: OrderedDict[tuple[object, ...], tuple[float, tuple[RoadRoute, ...]]] = OrderedDict()
        self._cache_lock = RLock()

    @classmethod
    def from_environment(cls, base_url: str) -> OSRMTableRoutingProvider:
        return cls(
            base_url,
            profile=os.getenv("P036_OSRM_ROUTING_PROFILE", "driving"),
            timeout_seconds=float(os.getenv("P036_OSRM_TIMEOUT_SECONDS", "10")),
            cache_settings=RoutingCacheSettings.from_environment(),
        )

    def route_table(
        self, latitude: float, longitude: float, destinations: tuple[tuple[str, float, float], ...]
    ) -> tuple[RoadRoute, ...]:
        if not destinations:
            return ()
        cache_key = self._cache_key(latitude, longitude, destinations)
        cached = self._read_cache(cache_key)
        if cached is not None:
            LOGGER.info("routing_cache_hit profile=%s destination_count=%d", self._profile, len(destinations))
            return cached

        LOGGER.info("routing_cache_miss profile=%s destination_count=%d", self._profile, len(destinations))
        started_at = self._clock()
        coordinates = ";".join([f"{longitude},{latitude}", *(f"{lng},{lat}" for _, lat, lng in destinations)])
        destination_indexes = ";".join(str(index) for index in range(1, len(destinations) + 1))
        url = f"{self._base_url}/table/v1/{self._profile}/{coordinates}?{urlencode({'sources': '0', 'destinations': destination_indexes, 'annotations': 'distance,duration'})}"
        try:
            with urlopen(url, timeout=self._timeout) as response:  # noqa: S310 -- URL is configured application infrastructure.
                payload = json.loads(response.read())
        except OSError as error:
            raise RoutingError("OSRM table request failed") from error
        finally:
            LOGGER.info(
                "osrm_table_request_completed profile=%s destination_count=%d duration_ms=%d",
                self._profile,
                len(destinations),
                round((self._clock() - started_at) * 1000),
            )
        durations, distances = payload.get("durations"), payload.get("distances")
        if payload.get("code") != "Ok" or not isinstance(durations, list) or not isinstance(distances, list):
            raise RoutingError(f"OSRM table response invalid: {payload.get('code', 'unknown')}")
        if len(durations) != 1 or len(distances) != 1 or len(durations[0]) != len(destinations):
            raise RoutingError("OSRM table response does not cover every candidate")
        routes: list[RoadRoute] = []
        for (station_id, _, _), duration, distance in zip(destinations, durations[0], distances[0], strict=True):
            if (
                duration is None
                or distance is None
                or not math.isfinite(float(duration))
                or not math.isfinite(float(distance))
            ):
                raise RoutingError(f"OSRM route is unavailable for {station_id}")
            routes.append(
                RoadRoute(
                    station_id, round(float(distance) / 1000, 3), max(1, math.ceil(float(duration) / 60)), "OSRM_TABLE"
                )
            )
        result = tuple(routes)
        self._write_cache(cache_key, result)
        return result

    def _cache_key(
        self,
        latitude: float,
        longitude: float,
        destinations: tuple[tuple[str, float, float], ...],
    ) -> tuple[object, ...]:
        precision = self._cache_settings.origin_precision
        return (
            self._profile,
            round(latitude, precision),
            round(longitude, precision),
            tuple((station_id, latitude, longitude) for station_id, latitude, longitude in destinations),
        )

    def _read_cache(self, key: tuple[object, ...]) -> tuple[RoadRoute, ...] | None:
        if not self._cache_settings.enabled:
            return None
        with self._cache_lock:
            item = self._cache.get(key)
            if item is None:
                return None
            expires_at, routes = item
            if self._clock() >= expires_at:
                del self._cache[key]
                return None
            self._cache.move_to_end(key)
            return routes

    def _write_cache(self, key: tuple[object, ...], routes: tuple[RoadRoute, ...]) -> None:
        if not self._cache_settings.enabled:
            return
        with self._cache_lock:
            self._cache[key] = (self._clock() + self._cache_settings.ttl_seconds, routes)
            self._cache.move_to_end(key)
            while len(self._cache) > self._cache_settings.max_entries:
                self._cache.popitem(last=False)
