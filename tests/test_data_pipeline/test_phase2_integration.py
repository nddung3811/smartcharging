from __future__ import annotations

import hashlib
from pathlib import Path

from src.data_pipeline.adapters.acn import ACNSnapshotManifest, load_raw_records, normalize_acn_records
from src.data_pipeline.catalogs.charger import default_charger_catalog
from src.data_pipeline.catalogs.vehicle import default_vehicle_catalog
from src.data_pipeline.manifests import load_profile_manifest
from src.data_pipeline.scenario_generator import CatalogBackedScenarioProvider
from src.data_pipeline.templates import build_empirical_session_template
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
    fixture = ROOT / "tests" / "fixtures" / "acn" / "minimal_sessions.jsonl"
    records = load_raw_records(fixture)
    snapshot = ACNSnapshotManifest(
        "acn-caltech-recorded-fixture-2026-08",
        "ACN recorded minimal fixture",
        "2026-08-21T00:00:00+00:00",
        {"site": "CALTECH", "fixture": True},
        "recorded-fixture",
        len(records),
        hashlib.sha256(fixture.read_bytes()).hexdigest(),
    )
    normalized = normalize_acn_records(records, snapshot=snapshot)
    template = build_empirical_session_template(
        normalized.sessions,
        template_id="acn_caltech_smoke_v1",
        dataset_snapshot_id=snapshot.dataset_snapshot_id,
        source_name=snapshot.source_name,
    )
    profile = load_profile_manifest(ROOT / "data" / "manifests" / "profiles.json", "acn_calibrated_smoke")
    return CatalogBackedScenarioProvider(
        profile,
        default_vehicle_catalog(),
        default_charger_catalog(),
        session_template=template,
    )


def test_acn_calibrated_scenario_runs_through_existing_simulator() -> None:
    generated = _provider().generate(31)
    result = run_scenario(generated.config, BaselinePolicy.EARLIEST_COMPLETION, 1, 1.0)

    assert len(result.outcomes) == len(generated.config.workload)
    assert result.metrics.hard_constraint_violations == 0


def test_acn_calibrated_scenario_crosses_existing_m3_boundary() -> None:
    generated = _provider().generate(31)
    config = generated.config
    request = config.workload[0]
    now = request.arrival_minute
    rolling = RollingOptimizationConfig(15, 180)
    snapshot = NetworkSnapshotInput(
        now,
        tuple(
            StationRuntimeState(
                now,
                station,
                (),
                ReferencePlan.empty(),
                PlanSource.NONE,
                GuaranteeStatus.NONE,
                (),
                0,
                rolling,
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
                StationTravelTime(
                    station.id,
                    config.travel_time_matrix.minutes_between(request.origin_id, station.id),
                )
                for station in config.stations
            ),
            5.0,
        ),
        3,
    )

    assert result.offers
    assert {offer.status.value for offer in result.offers} <= {
        "VERIFIED_FEASIBLE",
        "PROVEN_INFEASIBLE",
        "UNRESOLVED",
    }
