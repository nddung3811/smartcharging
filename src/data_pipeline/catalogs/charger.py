"""Small curated VinFast/V-Green charger catalog for Phase 1."""

from __future__ import annotations

from src.data_pipeline.contracts import (
    CanonicalCharger,
    CanonicalConnectorType,
    ProvenanceRecord,
    ProvenanceType,
)
from src.data_pipeline.validation import validate_charger_catalog

_CATALOG_SNAPSHOT = "vinfast-vgreen-curated-2026-08"
_CATALOG_VERSION = "1.0"


def _charger_provenance(charger_id: str) -> ProvenanceRecord:
    return ProvenanceRecord(
        provenance_type=ProvenanceType.REAL,
        source_type="OFFICIAL_HARDWARE_CATALOG",
        source_name="VinFast/V-Green official charging specifications",
        dataset_snapshot_id=_CATALOG_SNAPSHOT,
        source_version=_CATALOG_VERSION,
        transformation="curated_normalized_catalog",
        transformation_version="1.0",
        synthetic_flag=False,
        quality_flags=(f"charger:{charger_id}",),
    )


def default_charger_catalog() -> tuple[CanonicalCharger, ...]:
    values = (
        CanonicalCharger("AC_11", 11.0, CanonicalConnectorType.TYPE2_AC, _charger_provenance("AC_11")),
        CanonicalCharger("DC_30", 30.0, CanonicalConnectorType.CCS2_DC, _charger_provenance("DC_30")),
        CanonicalCharger("DC_60", 60.0, CanonicalConnectorType.CCS2_DC, _charger_provenance("DC_60")),
        CanonicalCharger("DC_150", 150.0, CanonicalConnectorType.CCS2_DC, _charger_provenance("DC_150")),
        CanonicalCharger("DC_300", 300.0, CanonicalConnectorType.CCS2_DC, _charger_provenance("DC_300")),
    )
    return validate_charger_catalog(values)


def charger_by_id(charger_catalog: tuple[CanonicalCharger, ...], catalog_id: str) -> CanonicalCharger:
    for charger in charger_catalog:
        if charger.charger_catalog_id == catalog_id:
            return charger
    raise KeyError(f"unknown charger catalog entry: {catalog_id}")
