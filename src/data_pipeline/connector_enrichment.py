"""Conservative public-source connector enrichment for selected demo regions."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace

from src.data_pipeline.station_registry import RegistryStation, haversine_km
from src.domain.charging import ConnectorType


def enrich_from_osm(stations: Iterable[RegistryStation], elements: Iterable[dict[str, object]]) -> tuple[RegistryStation, ...]:
    sources = tuple(_source(element) for element in elements)
    return tuple(_enrich(station, sources) for station in stations)


def _enrich(station: RegistryStation, sources: tuple[dict[str, object] | None, ...]) -> RegistryStation:
    matches = [source for source in sources if source and _matches(station, source)]
    if len(matches) != 1:
        return station
    source = matches[0]
    connectors = tuple(source["connectors"])
    return replace(station, connector_types=connectors, connector_provenance={
        "source_name": "OpenStreetMap", "external_source_id": source["id"], "explicit_connector_values": source["values"],
        "match_method": "coordinate" if source["distance_m"] <= 50 else "coordinate_plus_name", "match_confidence": "HIGH",
    })


def _source(element: dict[str, object]) -> dict[str, object] | None:
    tags = element.get("tags")
    if not isinstance(tags, dict):
        return None
    connectors = []
    values = []
    for key, connector in (("socket:type2_combo", ConnectorType.CCS2), ("socket:chademo", ConnectorType.CHADEMO)):
        value = str(tags.get(key, "")).lower()
        if value in {"yes", "1", "true", "2", "available"}:
            connectors.append(connector)
            values.append(f"{key}={value}")
    center = element.get("center") if isinstance(element.get("center"), dict) else {}
    latitude, longitude = element.get("lat", center.get("lat")), element.get("lon", center.get("lon"))
    if not connectors or not isinstance(latitude, int | float) or not isinstance(longitude, int | float):
        return None
    return {"id": f"osm:{element.get('type')}:{element.get('id')}", "lat": latitude, "lon": longitude, "name": str(tags.get("name", "")), "connectors": tuple(connectors), "values": values}


def _matches(station: RegistryStation, source: dict[str, object]) -> bool:
    distance = haversine_km(station.latitude, station.longitude, float(source["lat"]), float(source["lon"])) * 1000
    source["distance_m"] = distance
    if distance <= 50:
        return True
    return distance <= 250 and bool(_tokens(station.name) & _tokens(str(source["name"])))


def _tokens(value: str) -> set[str]: return {token for token in value.lower().split() if len(token) >= 4}
