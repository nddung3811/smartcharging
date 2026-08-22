from __future__ import annotations

from src.data_pipeline.consumer_scenarios import build_profile_scenario
from src.evaluation.benchmark import default_benchmark_settings, profile_benchmark_matrix, run_benchmark
from src.product.demo import ProductDemoService


def test_profile_backed_benchmark_uses_one_reproducible_scenario_for_all_policies() -> None:
    instances = profile_benchmark_matrix("acn_osrm_smoke", (1,))
    report = run_benchmark(instances, default_benchmark_settings())

    assert report.provenance.value == "PROFILE_BACKED"
    assert len(report.runs) == 4
    assert len({record.config_identity for record in report.runs}) == 1
    assert len({record.scenario_identity for record in report.runs}) == 1
    assert report.runs[0].profile_id == "acn_osrm_smoke"
    assert report.runs[0].dataset_snapshot_id == "osm-osrm-recorded-fixture-2026-08"


def test_profile_backed_scenario_identity_is_golden_and_deterministic() -> None:
    first = build_profile_scenario("acn_osrm_smoke", 1)
    second = build_profile_scenario("acn_osrm_smoke", 1)

    assert first.manifest.scenario_identity == second.manifest.scenario_identity
    assert first.manifest.scenario_identity == ("20be8ee64c99d54045aff5f9765017df627574ba013a42003ad0fbab0cd3aa09")
    assert first.config == second.config


def test_profile_backed_product_initializes_from_prepared_scenario() -> None:
    service = ProductDemoService(data_profile="acn_osrm_smoke", data_seed=1)
    snapshot = service.snapshot()

    assert snapshot["data_profile"]["profile_id"] == "acn_osrm_smoke"
    assert snapshot["data_profile"]["scenario_identity"]
    assert [station["id"] for station in snapshot["stations"]] == ["station-a", "station-b", "station-c"]
    assert all(station["chargers"] for station in snapshot["stations"])


def test_profile_backed_product_supports_existing_driver_flow() -> None:
    service = ProductDemoService(data_profile="acn_osrm_smoke", data_seed=1)
    result = service.recommend("RQ-profile", "Need 20 kWh before 18:00")

    assert result["offers"]
    assert {offer["status"] for offer in result["offers"]} <= {"VERIFIED_FEASIBLE", "PROVEN_INFEASIBLE", "UNRESOLVED"}


def test_fault_profile_is_supported_by_the_fair_four_policy_comparison() -> None:
    instances = profile_benchmark_matrix("acn_osrm_fault_smoke", (1,))
    report = run_benchmark(instances, default_benchmark_settings())

    assert len(report.runs) == 4
    assert len({record.config_identity for record in report.runs}) == 1
    assert len({record.fault_schedule_identity for record in report.runs}) == 1
    assert report.runs[0].fault_schedule_identity is not None
