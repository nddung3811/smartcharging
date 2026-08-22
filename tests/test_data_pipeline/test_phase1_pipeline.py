from __future__ import annotations

from pathlib import Path

import pytest

from src.data_pipeline.catalogs.charger import default_charger_catalog
from src.data_pipeline.catalogs.vehicle import default_vehicle_catalog
from src.data_pipeline.contracts import ProvenanceType
from src.data_pipeline.domain_mapping import UnsupportedConnectorMappingError, map_charger
from src.data_pipeline.manifests import load_profile_manifest, load_source_manifest
from src.data_pipeline.scenario_generator import CatalogBackedScenarioProvider
from src.data_pipeline.validation import DataValidationError
from src.domain import ScenarioKind

ROOT = Path(__file__).parents[2]
PROFILE_MANIFEST = ROOT / "data" / "manifests" / "profiles.json"
SOURCE_MANIFEST = ROOT / "data" / "manifests" / "sources.json"


def _provider() -> CatalogBackedScenarioProvider:
    return CatalogBackedScenarioProvider(
        load_profile_manifest(PROFILE_MANIFEST, "catalog_smoke"),
        default_vehicle_catalog(),
        default_charger_catalog(),
    )


def test_manifests_and_catalogs_preserve_provenance() -> None:
    sources = load_source_manifest(SOURCE_MANIFEST)
    assert {item["provenance_type"] for item in sources} == {"REAL", "PURE_SYNTHETIC"}
    vehicles = default_vehicle_catalog()
    chargers = default_charger_catalog()
    assert all(item.provenance.provenance_type is ProvenanceType.REAL for item in vehicles + chargers)
    assert {item.charger_catalog_id for item in chargers} == {"AC_11", "DC_30", "DC_60", "DC_150", "DC_300"}


def test_phase1_catalog_smoke_is_deterministic() -> None:
    provider = _provider()
    first = provider.generate(7)
    second = provider.generate(7)

    assert first.manifest == second.manifest
    assert first.manifest.scenario_identity == second.manifest.scenario_identity
    assert first.config == second.config
    assert first.manifest.provenance_by_field["arrival_minute"] is ProvenanceType.PURE_SYNTHETIC
    assert all(charger.max_power_kw == 60.0 for station in first.config.stations for charger in station.chargers)
    assert all(request.required_connector_type.value == "CCS2" for request in first.config.workload)


def test_named_rng_streams_are_independent_and_stable() -> None:
    from src.data_pipeline.scenario_generator import NamedRngStreams

    first = NamedRngStreams(11)
    second = NamedRngStreams(11)
    first_vehicle = first.stream("vehicle_rng")
    second_vehicle = second.stream("vehicle_rng")
    assert [first_vehicle.random() for _ in range(2)] == [second_vehicle.random() for _ in range(2)]
    assert first.stream("vehicle_rng").random() != first.stream("fault_rng").random()


def test_type2_mapping_fails_explicitly_in_current_domain() -> None:
    ac11 = next(item for item in default_charger_catalog() if item.charger_catalog_id == "AC_11")
    with pytest.raises(UnsupportedConnectorMappingError, match="TYPE2_AC"):
        map_charger(ac11, charger_id="station-001-AC_11")


def test_phase1_behavior_is_not_mislabeled_as_calibrated() -> None:
    profile = load_profile_manifest(PROFILE_MANIFEST, "catalog_smoke")
    assert profile.behavior_provenance is ProvenanceType.PURE_SYNTHETIC
    assert profile.scenario_kind is ScenarioKind.NORMAL_DEMAND


def test_catalog_validation_rejects_pure_synthetic_vehicle_catalog() -> None:
    vehicle = default_vehicle_catalog()[0]
    from dataclasses import replace

    from src.data_pipeline.contracts import ProvenanceRecord
    from src.data_pipeline.validation import validate_vehicle_catalog

    synthetic = replace(
        vehicle,
        provenance=ProvenanceRecord(
            ProvenanceType.PURE_SYNTHETIC,
            "TEST",
            "test",
            "test-snapshot",
            synthetic_flag=True,
            synthetic_reason="test only",
        ),
    )
    with pytest.raises(DataValidationError):
        validate_vehicle_catalog((synthetic,))
