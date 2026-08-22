"""Small curated VinFast vehicle catalog for the Phase 1 integration."""

from __future__ import annotations

from src.data_pipeline.contracts import (
    CanonicalConnectorType,
    CanonicalVehicle,
    ProvenanceRecord,
    ProvenanceType,
)
from src.data_pipeline.validation import validate_vehicle_catalog

_CATALOG_SNAPSHOT = "vinfast-curated-2026-08"
_CATALOG_VERSION = "1.0"


def _vinfast_provenance(model: str) -> ProvenanceRecord:
    return ProvenanceRecord(
        provenance_type=ProvenanceType.REAL,
        source_type="OFFICIAL_SPEC",
        source_name="VinFast official vehicle specifications",
        dataset_snapshot_id=_CATALOG_SNAPSHOT,
        source_version=_CATALOG_VERSION,
        transformation="curated_normalized_catalog",
        transformation_version="1.0",
        synthetic_flag=False,
        quality_flags=(f"vehicle:{model}",),
    )


def default_vehicle_catalog() -> tuple[CanonicalVehicle, ...]:
    values = (
        CanonicalVehicle(
            "VF5",
            "STANDARD",
            37.23,
            37.23,
            6.6,
            50.0,
            (CanonicalConnectorType.TYPE2_AC, CanonicalConnectorType.CCS2_DC),
            _vinfast_provenance("VF5"),
        ),
        CanonicalVehicle(
            "VF6",
            "PLUS",
            59.60,
            None,
            7.2,
            100.0,
            (CanonicalConnectorType.TYPE2_AC, CanonicalConnectorType.CCS2_DC),
            _vinfast_provenance("VF6"),
        ),
        CanonicalVehicle(
            "VF7",
            "ECO",
            59.60,
            None,
            7.2,
            110.0,
            (CanonicalConnectorType.TYPE2_AC, CanonicalConnectorType.CCS2_DC),
            _vinfast_provenance("VF7"),
        ),
        CanonicalVehicle(
            "VF8",
            "STANDARD",
            87.70,
            None,
            11.0,
            149.0,
            (CanonicalConnectorType.TYPE2_AC, CanonicalConnectorType.CCS2_DC),
            _vinfast_provenance("VF8"),
        ),
    )
    return validate_vehicle_catalog(values)


def vehicle_by_id(vehicle_catalog: tuple[CanonicalVehicle, ...], model: str, variant: str) -> CanonicalVehicle:
    for vehicle in vehicle_catalog:
        if vehicle.vehicle_model == model and vehicle.variant == variant:
            return vehicle
    raise KeyError(f"unknown vehicle catalog entry: {model}/{variant}")
