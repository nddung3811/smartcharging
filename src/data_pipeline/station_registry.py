"""Compact, provenance-preserving registry for location candidate discovery."""
from __future__ import annotations

import csv
import json
import math
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from pathlib import Path

from src.domain.charging import ConnectorType

DEFAULT_MVP_STATION_REGISTRY_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "runtime" / "vgreen_station_registry.jsonl"
)


@dataclass(frozen=True, slots=True)
class RegistryStation:
    station_id: str
    name: str
    address: str | None
    latitude: float
    longitude: float
    connector_types: tuple[ConnectorType, ...]
    charger_count: int
    charger_power_kw: float
    site_power_kw: float
    province_code: str | None
    commune_name: str | None
    provenance: str
    config_src: str | None
    connector_provenance: dict[str, object] | None = None


@dataclass(frozen=True, slots=True)
class RegistryValidationReport:
    source_rows: int
    retained_rows: int
    missing_coordinates: int
    duplicate_station_ids: int
    invalid_power: int
    excluded_ac_only: int
    excluded_ambiguous_connector: int
    missing_site_power: int


def haversine_km(latitude: float, longitude: float, other_latitude: float, other_longitude: float) -> float:
    radius_km = 6371.0088
    lat_delta = math.radians(other_latitude - latitude)
    lon_delta = math.radians(other_longitude - longitude)
    value = math.sin(lat_delta / 2) ** 2 + math.cos(math.radians(latitude)) * math.cos(
        math.radians(other_latitude)
    ) * math.sin(lon_delta / 2) ** 2
    return radius_km * 2 * math.asin(math.sqrt(value))


def spatial_preselect(
    stations: Iterable[RegistryStation],
    *,
    latitude: float,
    longitude: float,
    connector_type: ConnectorType,
    limit: int = 50,
) -> tuple[tuple[RegistryStation, float], ...]:
    if not _valid_coordinate(latitude, longitude):
        raise ValueError("driver coordinates are invalid")
    if limit <= 0:
        raise ValueError("spatial preselection limit must be positive")
    candidates = [
        (station, haversine_km(latitude, longitude, station.latitude, station.longitude))
        for station in stations
        if connector_type in station.connector_types
    ]
    return tuple(sorted(candidates, key=lambda item: (item[1], item[0].station_id))[:limit])


def load_registry(path: Path) -> tuple[RegistryStation, ...]:
    with path.open(encoding="utf-8") as handle:
        return tuple(
            RegistryStation(
                station_id=row["station_id"], name=row["name"], address=row.get("address"),
                latitude=float(row["latitude"]), longitude=float(row["longitude"]),
                connector_types=tuple(ConnectorType(value) for value in row["connector_types"]),
                charger_count=int(row["charger_count"]), charger_power_kw=float(row["charger_power_kw"]),
                site_power_kw=float(row["site_power_kw"]), province_code=row.get("province_code"),
                commune_name=row.get("commune_name"), provenance=row["provenance"], config_src=row.get("config_src"),
                connector_provenance=row.get("connector_provenance"),
            )
            for row in (json.loads(line) for line in handle if line.strip())
        )


def build_registry(supply_csv: Path, canonical_rows: Iterable[dict[str, object]], *, simulated_connector: ConnectorType | None = None) -> tuple[tuple[RegistryStation, ...], RegistryValidationReport]:
    canonical = {str(row["station_id"]): row for row in canonical_rows if row.get("station_id")}
    records: list[RegistryStation] = []
    seen: set[str] = set()
    missing_coordinates = duplicate_station_ids = invalid_power = ac_only = ambiguous = missing_site_power = 0
    with supply_csv.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        station_id = row.get("station_id", "").strip()
        if not station_id or station_id in seen:
            duplicate_station_ids += 1
            continue
        seen.add(station_id)
        latitude, longitude = _float(row.get("lat")), _float(row.get("lng"))
        if latitude is None or longitude is None or not _valid_coordinate(latitude, longitude):
            missing_coordinates += 1
            continue
        asset = canonical.get(station_id, {})
        site_power = _float(asset.get("site_power_kw"))
        charger_power = _float(asset.get("max_power_kw_asset")) or _float(row.get("max_power_kw"))
        charger_count = _int(asset.get("n_guns_installed")) or _int(row.get("num_connectors"))
        if site_power is None:
            missing_site_power += 1
            continue
        if site_power <= 0 or charger_power is None or charger_power <= 0 or charger_count is None or charger_count <= 0:
            invalid_power += 1
            continue
        connectors, connector_reason = _map_connectors(str(row.get("connector_types", "")))
        if connector_reason == "AC_ONLY":
            ac_only += 1
            continue
        if connector_reason == "AMBIGUOUS":
            if simulated_connector is None or "DC" not in str(row.get("connector_types", "")).upper():
                ambiguous += 1
                continue
            connectors = (simulated_connector,)
        records.append(RegistryStation(
            station_id=station_id, name=row.get("name") or station_id, address=_text(asset.get("address")),
            latitude=latitude, longitude=longitude, connector_types=connectors, charger_count=charger_count,
            charger_power_kw=charger_power, site_power_kw=site_power, province_code=row.get("province_code") or None,
            commune_name=_text(asset.get("commune_name")), provenance=str(asset.get("provenance") or "VGreen canonical supply"),
            config_src=_text(asset.get("config_src")),
            connector_provenance=(
                {"source_name": "P-036", "explicit_connector_values": [], "match_method": "simulation_configuration",
                 "match_confidence": "P036_SIMULATED", "connector_type": simulated_connector.value}
                if connector_reason == "AMBIGUOUS" else None
            ),
        ))
    return tuple(records), RegistryValidationReport(
        len(rows), len(records), missing_coordinates, duplicate_station_ids, invalid_power, ac_only, ambiguous, missing_site_power
    )


def write_registry(path: Path, stations: Iterable[RegistryStation]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for station in stations:
            payload = asdict(station)
            payload["connector_types"] = [item.value for item in station.connector_types]
            handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")


def _map_connectors(raw: str) -> tuple[tuple[ConnectorType, ...], str | None]:
    """Map only explicit plug standards; power/current classes are not compatibility evidence."""
    text = raw.upper()
    connectors: list[ConnectorType] = []
    if any(token in text for token in ("CCS2", "CCS 2", "COMBO 2", "COMBO2")):
        connectors.append(ConnectorType.CCS2)
    if "CHADEMO" in text or "CHAdeMO".upper() in text:
        connectors.append(ConnectorType.CHADEMO)
    if connectors:
        return tuple(connectors), None
    if "AC" in text and "DC" not in text:
        return (), "AC_ONLY"
    return (), "AMBIGUOUS"


def _float(value: object) -> float | None:
    try:
        result = float(str(value))
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _int(value: object) -> int | None:
    number = _float(value)
    return int(number) if number is not None and number.is_integer() else None


def _valid_coordinate(latitude: float, longitude: float) -> bool:
    return math.isfinite(latitude) and math.isfinite(longitude) and -90 <= latitude <= 90 and -180 <= longitude <= 180


def _text(value: object) -> str | None:
    return str(value) if value not in (None, "") else None
