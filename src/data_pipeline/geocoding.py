"""Bounded address-to-coordinate boundary for Product location conversations."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlencode
from urllib.request import Request, urlopen


class GeocodingError(RuntimeError):
    """An address cannot be resolved into a trustworthy coordinate."""


@dataclass(frozen=True, slots=True)
class GeocodedLocation:
    latitude: float
    longitude: float
    label: str
    source: str

    def __post_init__(self) -> None:
        if not all(math.isfinite(value) for value in (self.latitude, self.longitude)):
            raise ValueError("geocoded coordinates must be finite")
        if not -90 <= self.latitude <= 90 or not -180 <= self.longitude <= 180:
            raise ValueError("geocoded coordinates are outside geographic bounds")
        if not self.label.strip() or not self.source.strip():
            raise ValueError("geocoded location requires label and source")


class GeocodingProvider(Protocol):
    def geocode(self, query: str) -> GeocodedLocation:
        """Resolve one user-supplied address or raise a typed failure."""


@dataclass(frozen=True, slots=True)
class NominatimGeocodingProvider:
    base_url: str
    user_agent: str = "P-036-EV-charging-demo/1.0"
    timeout_seconds: float = 5.0

    def geocode(self, query: str) -> GeocodedLocation:
        text = query.strip()
        if not text:
            raise GeocodingError("address is empty")
        params = urlencode({"q": text, "format": "jsonv2", "limit": 1, "countrycodes": "vn"})
        request = Request(
            f"{self.base_url.rstrip('/')}/search?{params}",
            headers={"Accept": "application/json", "User-Agent": self.user_agent},
        )
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:  # noqa: S310 - configured provider boundary
                payload = json.loads(response.read().decode("utf-8"))
        except (OSError, ValueError, json.JSONDecodeError) as error:
            raise GeocodingError("address provider is unavailable") from error
        if not isinstance(payload, list) or not payload or not isinstance(payload[0], dict):
            raise GeocodingError("address was not found")
        first = payload[0]
        try:
            return GeocodedLocation(
                float(first["lat"]),
                float(first["lon"]),
                str(first.get("display_name") or text),
                "NOMINATIM",
            )
        except (KeyError, TypeError, ValueError) as error:
            raise GeocodingError("address provider returned invalid coordinates") from error
