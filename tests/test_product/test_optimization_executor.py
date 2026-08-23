from __future__ import annotations

from typing import Any

import src.product.optimization_executor as executor_module
from src.product.optimization_executor import LocationOptimizationExecutor


def test_executor_requests_clarification_without_persisted_location() -> None:
    outcome = LocationOptimizationExecutor()(
        {"requests": [{"request_id": "req-one", "constraints": None}]},
        "req-one",
    )
    assert outcome.request_status == "CLARIFICATION_REQUIRED"
    assert outcome.offers == ()
    assert outcome.solver_metadata == {
        "executor": "location-optimizer-v1",
        "reason": "LOCATION_AND_CHARGING_CONSTRAINTS_REQUIRED",
    }


def test_executor_publishes_only_existing_verified_workflow_output(monkeypatch) -> None:
    captured: dict[str, Any] = {}

    class FakeProductService:
        def __init__(self, *, clock_mode: str) -> None:
            captured["clock_mode"] = clock_mode

        def recommend_location(self, request_id: str, **values: Any) -> dict[str, Any]:
            captured["request_id"] = request_id
            captured.update(values)
            return {
                "candidate_count": 1,
                "candidates": [{"routing_source": "OSRM"}],
                "offers": [
                    {
                        "offer_id": "offer-one",
                        "station_id": "vn-c-hno0024",
                        "status": "VERIFIED_FEASIBLE",
                        "source_version": "source-one",
                        "road_distance_km": 1.5,
                        "travel_time_min": 3,
                        "completion_minute": 720,
                        "economic": {"estimated_procurement_cost": "35789.000"},
                    }
                ],
            }

    monkeypatch.setattr(executor_module, "ProductDemoService", FakeProductService)
    snapshot = {
        "station_catalog_version": "registry-one",
        "requests": [
            {
                "request_id": "req-one",
                "constraints": {
                    "latitude": 21.012,
                    "longitude": 105.849,
                    "connector_type": "CCS2",
                    "required_energy_kwh": 11.2,
                    "max_power_kw": 36,
                    "energy_deadline_at": "2026-08-25T01:30:00+07:00",
                    "candidate_limit": 10,
                },
            },
            {"request_id": "req-two", "constraints": None},
        ],
    }
    outcome = LocationOptimizationExecutor()(snapshot, "req-one")

    assert captured["request_id"] == "req-one"
    assert captured["connector_type"].value == "CCS2"
    assert outcome.request_status == "OPTIONS_AVAILABLE"
    assert outcome.offers[0]["station_id"] == "vn-c-hno0024"
    assert {item["policy_id"] for item in outcome.policy_results} == {
        "P036",
        "NEAREST_STATION",
        "LEAST_LOADED",
        "EARLIEST_COMPLETION",
    }
    assert {item["request_denominator"] for item in outcome.policy_results} == {2}
    assert outcome.policy_results[0]["metrics"]["comparison_status"] == "EVALUATED"
    assert outcome.policy_results[0]["metrics"]["selected_station_id"] == "vn-c-hno0024"
    least_loaded = next(item for item in outcome.policy_results if item["policy_id"] == "LEAST_LOADED")
    assert least_loaded["metrics"]["comparison_status"] == "UNAVAILABLE"
    assert least_loaded["metrics"]["unavailable_reason"] == "RUNTIME_LOAD_SOURCE_UNAVAILABLE"
    assert outcome.artifacts["policy_comparison"] == list(outcome.policy_results)


def test_executor_revalidates_driver_selection_without_silent_reassignment(monkeypatch) -> None:
    class FakeProductService:
        def __init__(self, *, clock_mode: str) -> None:
            del clock_mode

        def recommend_location(self, request_id: str, **values: Any) -> dict[str, Any]:
            del request_id, values
            return {
                "candidate_count": 2,
                "candidates": [],
                "offers": [
                    {"offer_id": "one", "station_id": "station-one", "status": "VERIFIED_FEASIBLE"},
                    {"offer_id": "two", "station_id": "station-two", "status": "VERIFIED_FEASIBLE"},
                ],
            }

    monkeypatch.setattr(executor_module, "ProductDemoService", FakeProductService)
    snapshot = {
        "runtime": {"source": "UNAVAILABLE"},
        "requests": [
            {
                "request_id": "req-one",
                "selection_intent": {"station_id": "station-two"},
                "constraints": {
                    "latitude": 21.012,
                    "longitude": 105.849,
                    "connector_type": "CCS2",
                    "required_energy_kwh": 11.2,
                    "max_power_kw": 36,
                    "energy_deadline_at": "2026-08-25T01:30:00+07:00",
                },
            }
        ],
    }
    outcome = LocationOptimizationExecutor()(snapshot, "req-one")
    assert outcome.request_status == "SELECTION_REVALIDATED"
    assert outcome.offers[0]["station_id"] == "station-two"
    assert outcome.artifacts["selection_validation"] == {
        "station_id": "station-two",
        "status": "PASS",
        "network_snapshot_version": None,
    }
    assert outcome.policy_results[0]["metrics"]["selected_station_id"] == "station-one"
