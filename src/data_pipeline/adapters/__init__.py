"""External data adapters for the offline data lane."""

from src.data_pipeline.adapters.acn import (
    ACNNormalizationResult,
    ACNSnapshotManifest,
    download_acn_snapshot,
    normalize_acn_records,
)
from src.data_pipeline.adapters.vinuni import (
    DataClassification,
    VinUniSnapshotManifest,
    discover_vinuni_schema,
    normalize_vinuni_sessions,
    pseudonymous_actor_id,
)

__all__ = [
    "ACNNormalizationResult",
    "ACNSnapshotManifest",
    "download_acn_snapshot",
    "normalize_acn_records",
    "DataClassification",
    "VinUniSnapshotManifest",
    "discover_vinuni_schema",
    "normalize_vinuni_sessions",
    "pseudonymous_actor_id",
]
from src.data_pipeline.adapters.osm import record_osm_snapshot
from src.data_pipeline.adapters.osrm import OSRMClient, OSRMConfig

__all__ = ["OSRMClient", "OSRMConfig", "record_osm_snapshot"]
