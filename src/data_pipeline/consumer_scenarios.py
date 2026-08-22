"""Prepared profile scenarios for offline consumers such as benchmark and Product."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from src.data_pipeline.adapters.acn import ACNSnapshotManifest, load_raw_records, normalize_acn_records
from src.data_pipeline.catalogs.charger import default_charger_catalog
from src.data_pipeline.catalogs.vehicle import default_vehicle_catalog
from src.data_pipeline.faults import reliability_source_from_manifest
from src.data_pipeline.manifests import (
    load_fault_profile_manifest,
    load_profile_manifest,
    load_reliability_manifest,
)
from src.data_pipeline.scenario_generator import CatalogBackedScenarioProvider, GeneratedScenario
from src.data_pipeline.templates import build_empirical_session_template
from src.data_pipeline.travel import CachedTravelMatrixProvider, build_osrm_matrix

ROOT = Path(__file__).parents[2]
PROFILE_MANIFEST = ROOT / "data" / "manifests" / "profiles.json"
FAULT_PROFILE_MANIFEST = ROOT / "data" / "manifests" / "fault_profiles.json"
RELIABILITY_MANIFEST = ROOT / "data" / "manifests" / "reliability_sources.json"
ACN_FIXTURE = ROOT / "data" / "demo" / "acn" / "minimal_sessions.jsonl"
OSRM_FIXTURE = ROOT / "data" / "demo" / "osrm" / "table_response.json"


def build_profile_scenario(profile_id: str, seed: int) -> GeneratedScenario:
    """Build one prepared, deterministic scenario without live external access."""
    profile = load_profile_manifest(PROFILE_MANIFEST, profile_id)
    template = None
    if profile.behavior_template_id is not None:
        records = load_raw_records(ACN_FIXTURE)
        snapshot = ACNSnapshotManifest(
            "acn-caltech-recorded-fixture-2026-08",
            "ACN recorded demo fixture",
            "2026-08-21T00:00:00+00:00",
            {"site": "CALTECH", "fixture": True},
            "recorded-fixture",
            len(records),
            hashlib.sha256(ACN_FIXTURE.read_bytes()).hexdigest(),
        )
        sessions = normalize_acn_records(records, snapshot=snapshot).sessions
        template = build_empirical_session_template(
            sessions,
            template_id=profile.behavior_template_id,
            dataset_snapshot_id=snapshot.dataset_snapshot_id,
            source_name=snapshot.source_name,
        )

    travel_provider = None
    if profile.travel_provenance.value == "DERIVED":
        response = json.loads(OSRM_FIXTURE.read_text(encoding="utf-8"))
        origin_ids = (
            "origin-001",
            "origin-002",
            "origin-003",
            "station-001",
            "station-002",
            "station-003",
        )
        matrix = build_osrm_matrix(
            response=response,
            origin_ids=origin_ids,
            station_ids=("station-001", "station-002", "station-003"),
            osm_snapshot_id="osm-osrm-recorded-fixture-2026-08",
            routing_engine_version="5.27.1-fixture",
            routing_profile="driving",
            matrix_id=profile.travel_matrix_id,
            generated_at="2026-08-22T00:00:00+00:00",
        )
        travel_provider = CachedTravelMatrixProvider(matrix)

    fault_profile = None
    reliability_source = None
    if profile.fault_profile_id is not None:
        fault_profile = load_fault_profile_manifest(FAULT_PROFILE_MANIFEST, profile.fault_profile_id)
        source_raw = load_reliability_manifest(RELIABILITY_MANIFEST)[0]
        reliability_source = reliability_source_from_manifest(source_raw)

    provider = CatalogBackedScenarioProvider(
        profile,
        default_vehicle_catalog(),
        default_charger_catalog(),
        session_template=template,
        travel_provider=travel_provider,
        fault_profile=fault_profile,
        reliability_source=reliability_source,
    )
    return provider.generate(seed)
