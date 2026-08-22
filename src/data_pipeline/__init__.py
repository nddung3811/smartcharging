"""Phase 1 offline data pipeline contracts and scenario generation."""

from src.data_pipeline.consumer_scenarios import build_profile_scenario
from src.data_pipeline.contracts import (
    CanonicalCharger,
    CanonicalChargingSession,
    CanonicalConnectorType,
    CanonicalVehicle,
    ProvenanceRecord,
    ProvenanceType,
    ScenarioManifest,
)
from src.data_pipeline.domain_mapping import UnsupportedConnectorMappingError
from src.data_pipeline.faults import (
    CanonicalFaultEvent,
    FaultMode,
    FaultProfile,
    FaultSchedule,
    FaultSeverity,
    ReliabilitySource,
    generate_fault_schedule,
    reliability_source_from_manifest,
)
from src.data_pipeline.geography import CoordinateCatalog, CoordinateRecord, OSMSnapshotManifest
from src.data_pipeline.profiles import ScenarioProfile
from src.data_pipeline.scenario_generator import (
    CatalogBackedScenarioProvider,
    GeneratedScenario,
    NamedRngStreams,
)
from src.data_pipeline.telemetry import CanonicalTelemetryEvent, ReconciliationResult, TelemetryRuntimeIngestor
from src.data_pipeline.templates import EmpiricalSessionTemplate, build_empirical_session_template
from src.data_pipeline.travel import (
    CachedTravelMatrixProvider,
    CanonicalTravelTime,
    CanonicalTravelTimeMatrix,
    MissingTravelPairError,
    SyntheticTravelMatrixProvider,
    TravelMatrixError,
    load_travel_matrix_cache,
    matrix_identity,
    write_travel_matrix_cache,
)

__all__ = [
    "CanonicalCharger",
    "CanonicalChargingSession",
    "CanonicalConnectorType",
    "CanonicalVehicle",
    "CatalogBackedScenarioProvider",
    "GeneratedScenario",
    "NamedRngStreams",
    "ProvenanceRecord",
    "ProvenanceType",
    "ScenarioManifest",
    "ScenarioProfile",
    "UnsupportedConnectorMappingError",
    "EmpiricalSessionTemplate",
    "build_empirical_session_template",
    "CoordinateCatalog",
    "CoordinateRecord",
    "OSMSnapshotManifest",
    "CanonicalTravelTime",
    "CanonicalTravelTimeMatrix",
    "CachedTravelMatrixProvider",
    "SyntheticTravelMatrixProvider",
    "TravelMatrixError",
    "MissingTravelPairError",
    "matrix_identity",
    "load_travel_matrix_cache",
    "write_travel_matrix_cache",
    "CanonicalFaultEvent",
    "FaultMode",
    "FaultProfile",
    "FaultSchedule",
    "FaultSeverity",
    "ReliabilitySource",
    "generate_fault_schedule",
    "reliability_source_from_manifest",
    "build_profile_scenario",
    "CanonicalTelemetryEvent",
    "ReconciliationResult",
    "TelemetryRuntimeIngestor",
]
