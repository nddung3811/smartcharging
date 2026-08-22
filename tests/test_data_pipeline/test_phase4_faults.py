from __future__ import annotations

import hashlib
import json
from pathlib import Path

from src.data_pipeline.adapters.acn import ACNSnapshotManifest, load_raw_records, normalize_acn_records
from src.data_pipeline.catalogs.charger import default_charger_catalog
from src.data_pipeline.catalogs.vehicle import default_vehicle_catalog
from src.data_pipeline.faults import FaultMode, FaultSeverity, reliability_source_from_manifest
from src.data_pipeline.manifests import (
    load_fault_profile_manifest,
    load_profile_manifest,
    load_reliability_manifest,
)
from src.data_pipeline.scenario_generator import CatalogBackedScenarioProvider
from src.data_pipeline.templates import build_empirical_session_template
from src.data_pipeline.travel import CachedTravelMatrixProvider, build_osrm_matrix
from src.domain import ChargerStatus, NetworkState
from src.recommendation import BaselinePolicy
from src.runtime.models import (
    GuaranteeStatus,
    PlanSource,
    ReferencePlan,
    RollingOptimizationConfig,
    RuntimeObservation,
    StationRuntimeState,
)
from src.runtime.transitions import ChargerFaulted, ChargerRecovered, apply_message
from src.simulation import apply_charger_failure, run_scenario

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
    response["durations"].extend([[0, 601, 1201], [601, 0, 1801], [1201, 1801, 0]])
    response["distances"].extend([[0, 4500, 9200], [4500, 0, 13800], [9200, 13800, 0]])
    matrix = build_osrm_matrix(
        response=response,
        origin_ids=(
            "origin-001",
            "origin-002",
            "origin-003",
            "station-001",
            "station-002",
            "station-003",
        ),
        station_ids=("station-001", "station-002", "station-003"),
        osm_snapshot_id="osm-osrm-recorded-fixture-2026-08",
        routing_engine_version="5.27.1-fixture",
        routing_profile="driving",
        matrix_id="osrm-matrix-fixture-v1",
        generated_at="2026-08-22T00:00:00+00:00",
    )
    profile = load_profile_manifest(ROOT / "data" / "manifests" / "profiles.json", "acn_osrm_fault_smoke")
    reliability_raw = load_reliability_manifest(ROOT / "data" / "manifests" / "reliability_sources.json")[0]
    source = reliability_source_from_manifest(reliability_raw)
    fault_profile = load_fault_profile_manifest(
        ROOT / "data" / "manifests" / "fault_profiles.json", "single_charger_failure_sensitivity"
    )
    return CatalogBackedScenarioProvider(
        profile,
        default_vehicle_catalog(),
        default_charger_catalog(),
        session_template=template,
        travel_provider=CachedTravelMatrixProvider(matrix),
        fault_profile=fault_profile,
        reliability_source=source,
    )


def test_fault_schedule_is_deterministic_and_maps_to_existing_event() -> None:
    first = _provider().generate(31)
    second = _provider().generate(31)

    assert first.fault_schedule is not None
    assert first.fault_schedule.fault_schedule_id == second.fault_schedule.fault_schedule_id
    assert first.config.charger_failure_events == second.config.charger_failure_events
    event = first.fault_schedule.events[0]
    assert event.fault_mode is FaultMode.POWER_DELIVERY_FAILURE
    assert event.severity is FaultSeverity.SERVICE_BLOCKING
    assert event.category_provenance.provenance_type.value == "CALIBRATED_SYNTHETIC"
    assert event.timing_provenance.provenance_type.value == "PURE_SYNTHETIC"
    assert event.recovery_provenance.provenance_type.value == "PURE_SYNTHETIC"
    assert first.manifest.fault_schedule_id == first.fault_schedule.fault_schedule_id
    assert event.to_domain_event() in first.config.charger_failure_events


def test_generated_fault_runs_through_existing_simulator() -> None:
    generated = _provider().generate(31)
    result = run_scenario(generated.config, BaselinePolicy.EARLIEST_COMPLETION, 1, 1.0)

    assert result.outcomes
    assert generated.config.charger_failure_events
    event = generated.config.charger_failure_events[0]
    state = NetworkState({station.id: station for station in generated.config.stations}, event.occurred_minute)
    applied = apply_charger_failure(state, event)
    assert applied.is_success
    target = next(charger for charger in state.stations[event.station_id].chargers if charger.id == event.charger_id)
    assert target.status is ChargerStatus.FAULTED


def test_generated_schedule_uses_existing_runtime_fault_and_recovery_transitions() -> None:
    generated = _provider().generate(31)
    event = generated.fault_schedule.events[0]
    station = next(station for station in generated.config.stations if station.id == event.station_id)
    state = StationRuntimeState(
        event.fault_start_minute,
        station,
        (),
        ReferencePlan.empty(),
        PlanSource.NONE,
        GuaranteeStatus.NONE,
        (),
        0,
        RollingOptimizationConfig(15, 60),
    )
    faulted = apply_message(
        state,
        ChargerFaulted(
            event.fault_start_minute,
            1,
            RuntimeObservation(event.fault_start_minute, {}),
            event.station_id,
            event.charger_id,
        ),
    )
    assert faulted.applied
    assert any(charger.status is ChargerStatus.FAULTED for charger in faulted.state.station.chargers)
    recovered = apply_message(
        faulted.state,
        ChargerRecovered(
            event.recovery_minute or event.fault_start_minute,
            2,
            RuntimeObservation(event.recovery_minute or event.fault_start_minute, {}),
            event.station_id,
            event.charger_id,
        ),
    )
    assert recovered.applied
    assert all(charger.status is ChargerStatus.AVAILABLE for charger in recovered.state.station.chargers)
