"""Offline OSRM Table adapter. Live calls are preparation-time only."""

from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class OSRMConfig:
    base_url: str = "http://localhost:5000"
    routing_profile: str = "driving"
    timeout_seconds: float = 10.0

    @classmethod
    def from_environment(cls) -> OSRMConfig:
        return cls(
            base_url=os.getenv("OSRM_BASE_URL", "http://localhost:5000").rstrip("/"),
            routing_profile=os.getenv("OSRM_ROUTING_PROFILE", "driving"),
            timeout_seconds=float(os.getenv("OSRM_TIMEOUT_SECONDS", "10.0")),
        )


class OSRMClient:
    def __init__(self, config: OSRMConfig) -> None:
        self.config = config

    def table(
        self, coordinates: tuple[tuple[float, float], ...], sources: tuple[int, ...], destinations: tuple[int, ...]
    ) -> Mapping[str, object]:
        if not coordinates or not sources or not destinations:
            raise ValueError("OSRM table requires coordinates, sources and destinations")
        coordinate_text = ";".join(f"{longitude},{latitude}" for latitude, longitude in coordinates)
        query = urllib.parse.urlencode(
            {
                "sources": ";".join(map(str, sources)),
                "destinations": ";".join(map(str, destinations)),
                "annotations": "duration,distance",
            }
        )
        url = f"{self.config.base_url}/table/v1/{self.config.routing_profile}/{coordinate_text}?{query}"
        request = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(request, timeout=self.config.timeout_seconds) as response:
            payload = json.loads(response.read().decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("OSRM response must be a JSON object")
        return payload
