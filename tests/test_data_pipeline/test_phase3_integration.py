from __future__ import annotations

import hashlib
import json
from pathlib import Path

from src.data_pipeline.adapters.acn import ACNSnapshotManifest, load_raw_records, normalize_acn_records
from src.data_pipeline.catalogs.charger import default_charger_catalog
from src.data_pipeline.catalogs.vehicle import default_vehicle_catalog
from src.data_pipeline.manifests import load_profile_manifest
from src.data_pipeline.scenario_generator import CatalogBackedScenarioProvider
from src.data_pipeline.templates import build_empirical_session_template
from src.data_pipeline.travel import CachedTravelMatrixProvider, build_osrm_matrix
from src.network_offers.contracts import InitialNetworkRequest, NetworkPolicy, NetworkSnapshotInput, StationTravelTime
from src.network_offers.coordinator import recommend_initial_network
from src.recommendation import BaselinePolicy
from src.runtime.models import (
    GuaranteeStatus,
    PlanSource,
    ReferencePlan,
    RollingOptimizationConfig,
    StationRuntimeState,
)
from src.simulation import run_scenario

ROOT = Path(__file__).parents[2]


def _provider() -> CatalogBackedScenarioProvider:
    acn_path = ROOT / "tests" / "fixtures" / "acn" / "minimal_sessions.jsonl"
    records = load_raw_records(acn_path)
    snapshot = ACNSnapshotManifest(
        "acn-caltech-recorded-fixture-2026-08",
        "ACN recorded minimal fixture",
        "2026-08-21T00:00:00+00:00",
        {"site": "CALTECH", "fixture": True},
        "recorded-fixture",
        len(records),
        hashlib.sha256(acn_path.read_bytes()).hexdigest(),
    )
    sessions = normalize_acn_records(records, snapshot=snapshot).sessions
    template = build_empirical_session_template(
        sessions,
        template_id="acn_caltech_smoke_v1",
        dataset_snapshot_id=snapshot.dataset_snapshot_id,
        source_name=snapshot.source_name,
    )
    response = json.loads((ROOT / "tests" / "fixtures" / "osrm" / "table_response.json").read_text())
    matrix = build_osrm_matrix(
        response=response,
        origin_ids=("origin-001", "origin-002", "origin-003"),
        station_ids=("station-001", "station-002", "station-003"),
        osm_snapshot_id="osm-osrm-recorded-fixture-2026-08",
        routing_engine_version="5.27.1-fixture",
        routing_profile="driving",
        matrix_id="osrm-matrix-fixture-v1",
        generated_at="2026-08-22T00:00:00+00:00",
    )
    profile = load_profile_manifest(ROOT / "data" / "manifests" / "profiles.json", "acn_osrm_smoke")
    return CatalogBackedScenarioProvider(
        profile,
        default_vehicle_catalog(),
        default_charger_catalog(),
        session_template=template,
        travel_provider=CachedTravelMatrixProvider(matrix),
    )


def test_osrm_profile_runs_through_simulator_and_m3() -> None:
    generated = _provider().generate(31)
    config = generated.config

    assert generated.manifest.provenance_by_field["travel_time"].value == "DERIVED"
    assert config.travel_time_matrix.minutes_between("origin-001", "station-002") == 11
    assert run_scenario(config, BaselinePolicy.EARLIEST_COMPLETION, 1, 1.0).metrics.hard_constraint_violations == 0

    request = config.workload[0]
    now = request.arrival_minute
    rolling = RollingOptimizationConfig(15, 180)
    snapshot = NetworkSnapshotInput(
        now,
        tuple(
            StationRuntimeState(
                now, station, (), ReferencePlan.empty(), PlanSource.NONE, GuaranteeStatus.NONE, (), 0, rolling
            )
            for station in config.stations
        ),
    )
    result = recommend_initial_network(
        snapshot,
        InitialNetworkRequest(
            request.id,
            now,
            request.origin_id,
            request.required_connector_type,
            request.required_energy_kwh,
            request.max_charge_power_kw,
            request.deadline_minute,
            None,
            None,
            NetworkPolicy.EARLIEST_COMPLETION,
            tuple(
                StationTravelTime(station.id, config.travel_time_matrix.minutes_between(request.origin_id, station.id))
                for station in config.stations
            ),
            5.0,
        ),
        3,
    )
    assert result.offers
    assert {offer.status.value for offer in result.offers} <= {"VERIFIED_FEASIBLE", "PROVEN_INFEASIBLE", "UNRESOLVED"}


def test_osrm_profile_is_deterministic() -> None:
    first = _provider().generate(31)
    second = _provider().generate(31)
    assert first.manifest.scenario_identity == second.manifest.scenario_identity
    assert first.config.travel_time_matrix.minutes_by_origin == second.config.travel_time_matrix.minutes_by_origin
