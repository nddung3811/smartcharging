"""Offline travel-matrix contracts, providers and cache serialization."""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from src.data_pipeline.contracts import ProvenanceRecord, ProvenanceType
from src.domain import TravelTimeMatrix


class TravelMatrixError(ValueError):
    """Base error for invalid or incomplete travel data."""


class MissingTravelPairError(TravelMatrixError):
    """Raised when a requested origin/station pair is not in a cache."""


@dataclass(frozen=True, slots=True)
class CanonicalTravelTime:
    origin_id: str
    station_id: str
    distance_m: float | None
    travel_seconds: float
    provenance: ProvenanceRecord
    quality_flags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.origin_id or not self.station_id:
            raise ValueError("travel pair identifiers must not be empty")
        if self.distance_m is not None and self.distance_m < 0:
            raise ValueError("travel distance must not be negative")
        if not math.isfinite(self.travel_seconds) or self.travel_seconds < 0:
            raise ValueError("travel duration must be finite and non-negative")


@dataclass(frozen=True, slots=True)
class CanonicalTravelTimeMatrix:
    matrix_id: str
    osm_snapshot_id: str
    routing_engine: str
    routing_engine_version: str
    routing_profile: str
    generated_at: str
    entries: Mapping[str, Mapping[str, CanonicalTravelTime]]
    provenance: ProvenanceRecord
    quality_flags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not all(
            (
                self.matrix_id,
                self.osm_snapshot_id,
                self.routing_engine,
                self.routing_engine_version,
                self.routing_profile,
            )
        ):
            raise ValueError("travel matrix identity fields must not be empty")
        datetime.fromisoformat(self.generated_at.replace("Z", "+00:00"))
        if self.provenance.provenance_type is not ProvenanceType.DERIVED:
            raise ValueError("OSRM travel matrix provenance must be DERIVED")
        normalized = {origin_id: dict(stations) for origin_id, stations in self.entries.items()}
        if not normalized or any(not stations for stations in normalized.values()):
            raise ValueError("travel matrix must contain non-empty origin rows")
        expected = {station_id for stations in normalized.values() for station_id in stations}
        if any(set(stations) != expected for stations in normalized.values()):
            raise ValueError("travel matrix must be rectangular")
        object.__setattr__(self, "entries", normalized)

    @property
    def origin_ids(self) -> tuple[str, ...]:
        return tuple(sorted(self.entries))

    @property
    def station_ids(self) -> tuple[str, ...]:
        return tuple(sorted({station_id for row in self.entries.values() for station_id in row}))

    def validate_completeness(self, origin_ids: tuple[str, ...], station_ids: tuple[str, ...]) -> None:
        for origin_id in origin_ids:
            if origin_id not in self.entries:
                raise MissingTravelPairError(f"travel matrix is missing origin: {origin_id}")
            for station_id in station_ids:
                if station_id not in self.entries[origin_id]:
                    raise MissingTravelPairError(f"travel matrix is missing pair: {origin_id}/{station_id}")

    def to_domain(self, origin_ids: tuple[str, ...], station_ids: tuple[str, ...]) -> TravelTimeMatrix:
        self.validate_completeness(origin_ids, station_ids)
        return TravelTimeMatrix(
            {
                origin_id: {
                    station_id: math.ceil(self.entries[origin_id][station_id].travel_seconds / 60)
                    for station_id in station_ids
                }
                for origin_id in origin_ids
            }
        )

    def as_dict(self) -> dict[str, object]:
        return {
            "matrix_id": self.matrix_id,
            "osm_snapshot_id": self.osm_snapshot_id,
            "routing_engine": self.routing_engine,
            "routing_engine_version": self.routing_engine_version,
            "routing_profile": self.routing_profile,
            "generated_at": self.generated_at,
            "provenance": {
                "provenance_type": self.provenance.provenance_type.value,
                "source_type": self.provenance.source_type,
                "source_name": self.provenance.source_name,
                "dataset_snapshot_id": self.provenance.dataset_snapshot_id,
                "source_version": self.provenance.source_version,
                "transformation": self.provenance.transformation,
                "transformation_version": self.provenance.transformation_version,
            },
            "quality_flags": list(self.quality_flags),
            "entries": {
                origin_id: {
                    station_id: {
                        "origin_id": entry.origin_id,
                        "station_id": entry.station_id,
                        "distance_m": entry.distance_m,
                        "travel_seconds": entry.travel_seconds,
                        "quality_flags": list(entry.quality_flags),
                    }
                    for station_id, entry in sorted(stations.items())
                }
                for origin_id, stations in sorted(self.entries.items())
            },
        }


def matrix_identity(
    osm_snapshot_id: str,
    routing_engine_version: str,
    routing_profile: str,
    origins: Mapping[str, tuple[float, float]],
    stations: Mapping[str, tuple[float, float]],
) -> str:
    payload = {
        "osm_snapshot_id": osm_snapshot_id,
        "routing_engine_version": routing_engine_version,
        "routing_profile": routing_profile,
        "origins": sorted((key, *value) for key, value in origins.items()),
        "stations": sorted((key, *value) for key, value in stations.items()),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


class TravelMatrixProvider(Protocol):
    def resolve(self, origin_ids: tuple[str, ...], station_ids: tuple[str, ...], rng: object) -> TravelTimeMatrix: ...


@dataclass(frozen=True, slots=True)
class SyntheticTravelMatrixProvider:
    minimum_minutes: int
    maximum_minutes: int

    def resolve(self, origin_ids: tuple[str, ...], station_ids: tuple[str, ...], rng: object) -> TravelTimeMatrix:
        if self.minimum_minutes < 0 or self.maximum_minutes < self.minimum_minutes:
            raise ValueError("synthetic travel bounds are invalid")
        return TravelTimeMatrix(
            {
                origin_id: {
                    station_id: rng.randint(self.minimum_minutes, self.maximum_minutes) for station_id in station_ids
                }
                for origin_id in origin_ids
            }
        )


@dataclass(frozen=True, slots=True)
class CachedTravelMatrixProvider:
    matrix: CanonicalTravelTimeMatrix

    def resolve(self, origin_ids: tuple[str, ...], station_ids: tuple[str, ...], rng: object) -> TravelTimeMatrix:
        del rng
        return self.matrix.to_domain(origin_ids, station_ids)


def write_travel_matrix_cache(matrix: CanonicalTravelTimeMatrix, path: str | Path) -> None:
    location = Path(path)
    location.parent.mkdir(parents=True, exist_ok=True)
    location.write_text(json.dumps(matrix.as_dict(), indent=2, sort_keys=True), encoding="utf-8")


def build_osrm_matrix(
    *,
    response: Mapping[str, object],
    origin_ids: tuple[str, ...],
    station_ids: tuple[str, ...],
    osm_snapshot_id: str,
    routing_engine_version: str,
    routing_profile: str,
    origin_coordinates: Mapping[str, tuple[float, float]] | None = None,
    station_coordinates: Mapping[str, tuple[float, float]] | None = None,
    matrix_id: str | None = None,
    source_name: str = "OSRM Table API",
    generated_at: str | None = None,
) -> CanonicalTravelTimeMatrix:
    if response.get("code") != "Ok":
        raise TravelMatrixError(f"OSRM table request failed: {response.get('code', 'unknown')}")
    durations = response.get("durations")
    distances = response.get("distances")
    if not isinstance(durations, list) or len(durations) != len(origin_ids):
        raise TravelMatrixError("OSRM durations do not match origin count")
    if distances is not None and (not isinstance(distances, list) or len(distances) != len(origin_ids)):
        raise TravelMatrixError("OSRM distances do not match origin count")
    entries: dict[str, dict[str, CanonicalTravelTime]] = {}
    provenance = ProvenanceRecord(
        ProvenanceType.DERIVED,
        "OSRM_TABLE",
        source_name,
        osm_snapshot_id,
        source_version=routing_engine_version,
        transformation="OSRM Table response seconds/meters to P-036 travel matrix",
        transformation_version="phase3.0",
    )
    for row_index, origin_id in enumerate(origin_ids):
        row = durations[row_index]
        distance_row = distances[row_index] if distances is not None else None
        if not isinstance(row, list) or len(row) != len(station_ids):
            raise TravelMatrixError(f"OSRM durations row does not match station count for {origin_id}")
        if distance_row is not None and (not isinstance(distance_row, list) or len(distance_row) != len(station_ids)):
            raise TravelMatrixError(f"OSRM distances row does not match station count for {origin_id}")
        entries[origin_id] = {}
        for column_index, station_id in enumerate(station_ids):
            duration = row[column_index]
            if duration is None:
                raise MissingTravelPairError(f"OSRM route is unreachable: {origin_id}/{station_id}")
            distance = None if distance_row is None else distance_row[column_index]
            entries[origin_id][station_id] = CanonicalTravelTime(
                origin_id,
                station_id,
                None if distance is None else float(distance),
                float(duration),
                provenance,
            )
    return CanonicalTravelTimeMatrix(
        matrix_id=matrix_id
        or matrix_identity(
            osm_snapshot_id,
            routing_engine_version,
            routing_profile,
            origin_coordinates or {origin_id: (0.0, 0.0) for origin_id in origin_ids},
            station_coordinates or {station_id: (0.0, 0.0) for station_id in station_ids},
        ),
        osm_snapshot_id=osm_snapshot_id,
        routing_engine="OSRM",
        routing_engine_version=routing_engine_version,
        routing_profile=routing_profile,
        generated_at=generated_at or datetime.now(UTC).isoformat(),
        entries=entries,
        provenance=provenance,
    )


def load_travel_matrix_cache(path: str | Path) -> CanonicalTravelTimeMatrix:
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    provenance_data = document["provenance"]
    provenance = ProvenanceRecord(
        ProvenanceType(str(provenance_data["provenance_type"])),
        str(provenance_data["source_type"]),
        str(provenance_data["source_name"]),
        str(provenance_data["dataset_snapshot_id"]),
        source_version=provenance_data.get("source_version"),
        transformation=provenance_data.get("transformation"),
        transformation_version=provenance_data.get("transformation_version"),
    )
    entries = {
        str(origin_id): {
            str(station_id): CanonicalTravelTime(
                str(origin_id),
                str(station_id),
                None if raw.get("distance_m") is None else float(raw["distance_m"]),
                float(raw["travel_seconds"]),
                provenance,
                tuple(str(flag) for flag in raw.get("quality_flags", [])),
            )
            for station_id, raw in stations.items()
        }
        for origin_id, stations in document["entries"].items()
    }
    return CanonicalTravelTimeMatrix(
        matrix_id=str(document["matrix_id"]),
        osm_snapshot_id=str(document["osm_snapshot_id"]),
        routing_engine=str(document["routing_engine"]),
        routing_engine_version=str(document["routing_engine_version"]),
        routing_profile=str(document["routing_profile"]),
        generated_at=str(document["generated_at"]),
        entries=entries,
        provenance=provenance,
        quality_flags=tuple(str(flag) for flag in document.get("quality_flags", [])),
    )
