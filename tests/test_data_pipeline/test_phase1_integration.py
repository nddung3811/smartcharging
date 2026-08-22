from __future__ import annotations

from pathlib import Path

from src.data_pipeline.catalogs.charger import default_charger_catalog
from src.data_pipeline.catalogs.vehicle import default_vehicle_catalog
from src.data_pipeline.manifests import load_profile_manifest
from src.data_pipeline.scenario_generator import CatalogBackedScenarioProvider
from src.network_offers.contracts import (
    InitialNetworkRequest,
    NetworkPolicy,
    NetworkSnapshotInput,
    StationTravelTime,
)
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


def _generated():
    profile = load_profile_manifest(ROOT / "data" / "manifests" / "profiles.json", "catalog_smoke")
    provider = CatalogBackedScenarioProvider(profile, default_vehicle_catalog(), default_charger_catalog())
    return provider.generate(3)


def test_catalog_scenario_runs_through_existing_simulator() -> None:
    generated = _generated()
    result = run_scenario(generated.config, BaselinePolicy.EARLIEST_COMPLETION, 1, 1.0)

    assert result.seed == 3
    assert len(result.outcomes) == len(generated.config.workload)
    assert result.metrics.hard_constraint_violations == 0


def test_catalog_scenario_crosses_existing_m3_network_boundary() -> None:
    generated = _generated()
    config = generated.config
    current_minute = config.workload[0].arrival_minute
    rolling = RollingOptimizationConfig(15, 180)
    snapshot = NetworkSnapshotInput(
        current_minute,
        tuple(
            StationRuntimeState(
                current_minute,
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
    request = config.workload[0]
    result = recommend_initial_network(
        snapshot,
        InitialNetworkRequest(
            request.id,
            current_minute,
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
    assert any(offer.status.value == "VERIFIED_FEASIBLE" for offer in result.offers)
