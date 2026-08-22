"""Canonical coordinates and immutable geography snapshot metadata."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from src.data_pipeline.contracts import ProvenanceRecord


@dataclass(frozen=True, slots=True)
class CoordinateRecord:
    """A WGS84 point kept outside the runtime Station/EVRequest models."""

    record_id: str
    latitude: float
    longitude: float
    provenance: ProvenanceRecord
    quality_flags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.record_id:
            raise ValueError("coordinate record id must not be empty")
        if not -90 <= self.latitude <= 90:
            raise ValueError("latitude must be between -90 and 90")
        if not -180 <= self.longitude <= 180:
            raise ValueError("longitude must be between -180 and 180")


@dataclass(frozen=True, slots=True)
class CoordinateCatalog:
    origins: tuple[CoordinateRecord, ...]
    stations: tuple[CoordinateRecord, ...]

    def __post_init__(self) -> None:
        for records, label in ((self.origins, "origin"), (self.stations, "station")):
            ids = [record.record_id for record in records]
            if not ids:
                raise ValueError(f"{label} coordinate catalog must not be empty")
            if len(ids) != len(set(ids)):
                raise ValueError(f"{label} coordinate ids must be unique")


@dataclass(frozen=True, slots=True)
class OSMSnapshotManifest:
    dataset_snapshot_id: str
    source_name: str
    source_url: str
    region: str
    snapshot_date: str
    retrieved_at: str
    sha256: str
    file_size: int
    license: str

    def __post_init__(self) -> None:
        if not self.dataset_snapshot_id or not self.source_name or not self.region:
            raise ValueError("OSM snapshot identity fields must not be empty")
        datetime.fromisoformat(self.retrieved_at.replace("Z", "+00:00"))
        if self.file_size < 0:
            raise ValueError("OSM snapshot file size must not be negative")
        if len(self.sha256) != 64:
            raise ValueError("OSM snapshot sha256 must be a 64-character hex digest")
        int(self.sha256, 16)

    def as_dict(self) -> dict[str, object]:
        return {
            "dataset_snapshot_id": self.dataset_snapshot_id,
            "source_name": self.source_name,
            "source_url": self.source_url,
            "region": self.region,
            "snapshot_date": self.snapshot_date,
            "retrieved_at": self.retrieved_at,
            "sha256": self.sha256,
            "file_size": self.file_size,
            "license": self.license,
        }
