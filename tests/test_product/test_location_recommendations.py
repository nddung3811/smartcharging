from dataclasses import replace
from pathlib import Path

import pytest

from src.agents.m4.contracts import EvidenceKind, PendingOffer
from src.application.e2e import NormalE2EFlow
from src.data_pipeline.routing import RoadRoute, RoutingError
from src.data_pipeline.station_registry import RegistryStation
from src.domain.charging import ConnectorType
from src.product.demo import ProductDemoService


class FakeRouter:
    def route_table(self, latitude, longitude, destinations):
        routes = {"near": RoadRoute("near", 0.3, 12, "OSRM_TABLE"), "far": RoadRoute("far", 1.2, 3, "OSRM_TABLE")}
        return tuple(routes[station_id] for station_id, _, _ in destinations)


class RequestScopedRouter:
    def route_table(self, latitude, longitude, destinations):
        del longitude
        minutes = {"S1": 1, "S2": 60} if latitude == 21 else {"S1": 60, "S2": 1}
        return tuple(
            RoadRoute(station_id, float(minutes[station_id]), minutes[station_id], "OSRM_TABLE")
            for station_id, _, _ in destinations
        )


def _write_two_station_registry(path: Path) -> None:
    path.write_text(
        '{"station_id":"S1","name":"S1","address":null,"latitude":21,"longitude":105,"connector_types":["CCS2"],"charger_count":1,"charger_power_kw":60,"site_power_kw":60,"province_code":null,"commune_name":null,"provenance":"VGreen","config_src":null,"connector_provenance":{"match_confidence":"P036_SIMULATED"}}\n'
        '{"station_id":"S2","name":"S2","address":null,"latitude":21.1,"longitude":105.1,"connector_types":["CCS2"],"charger_count":1,"charger_power_kw":60,"site_power_kw":60,"province_code":null,"commune_name":null,"provenance":"VGreen","config_src":null,"connector_provenance":{"match_confidence":"P036_SIMULATED"}}\n',
        encoding="utf-8",
    )


def _recommend_two_station_location(service: ProductDemoService, request_id: str, latitude: float) -> dict:
    return service.recommend_location(
        request_id,
        latitude=latitude,
        longitude=105,
        connector_type=ConnectorType.CCS2,
        required_energy_kwh=5,
        max_power_kw=60,
        energy_deadline_minute=630,
        candidate_limit=2,
    )


def test_location_candidates_reach_existing_recommender_and_nearest_is_not_forced_first(tmp_path: Path) -> None:
    registry = tmp_path / "registry.jsonl"
    registry.write_text(
        '{"station_id":"near","name":"Near","address":null,"latitude":21.0,"longitude":105.0,"connector_types":["CCS2"],"charger_count":1,"charger_power_kw":30,"site_power_kw":30,"province_code":null,"commune_name":null,"provenance":"VGreen","config_src":null,"connector_provenance":{"match_confidence":"P036_SIMULATED"}}\n'
        '{"station_id":"far","name":"Far","address":null,"latitude":21.003,"longitude":105.003,"connector_types":["CCS2"],"charger_count":1,"charger_power_kw":120,"site_power_kw":120,"province_code":null,"commune_name":null,"provenance":"VGreen","config_src":null,"connector_provenance":{"match_confidence":"P036_SIMULATED"}}\n',
        encoding="utf-8",
    )
    service = ProductDemoService(station_registry_path=str(registry), routing_provider=FakeRouter())
    captured = []

    def recording_recommender(snapshot, request, k):
        captured.append((request, k))
        return service._deterministic_recommender(snapshot, request, k)

    service._recommender = recording_recommender
    payload = service.recommend_location("RQ-location", latitude=21.0, longitude=105.0, connector_type=ConnectorType.CCS2,
                                         required_energy_kwh=20, max_power_kw=120, energy_deadline_minute=900, candidate_limit=2)
    assert payload["candidate_count"] == 2
    assert payload["candidates"][0]["station_id"] == "far"
    assert payload["offers"][0]["station_id"] == "far"
    assert payload["offers"][0]["road_distance_km"] > payload["offers"][1]["road_distance_km"]
    assert payload["offers"][0]["travel_time_min"] == 3
    assert payload["offers"][0]["connector_provenance"]["match_confidence"] == "P036_SIMULATED"
    assert payload["offers"][0]["economic"]["currency"] == "VND"
    assert payload["offers"][0]["economic"]["tariff_profile_id"] == "vn-demo-tou-standard"
    assert payload["offers"][0]["economic"]["tariff_provenance"] == "P036_SIMULATED"
    assert payload["driver_location"] == {"latitude": 21.0, "longitude": 105.0}
    assert captured[0][0].per_station_solve_limit_seconds == 5.0
    assert captured[0][0].policy.value == "EARLIEST_COMPLETION"
    assert {item.station_id: item.travel_minutes for item in captured[0][0].travel_times} == {"near": 12, "far": 3}
    accepted = service.accept("RQ-location", "Accept far")
    assert accepted["outcome"]["kind"] == "ACTION_PROPOSAL_CREATED"
    assert accepted["outcome"]["proposal"]["non_binding"] is True


def test_location_routing_failure_is_explicit(tmp_path: Path) -> None:
    registry = tmp_path / "registry.jsonl"
    registry.write_text('{"station_id":"s","name":"S","address":null,"latitude":21,"longitude":105,"connector_types":["CCS2"],"charger_count":1,"charger_power_kw":60,"site_power_kw":60,"province_code":null,"commune_name":null,"provenance":"test","config_src":null}\n', encoding="utf-8")

    class FailingRouter:
        def route_table(self, latitude, longitude, destinations):
            raise RoutingError("offline")

    service = ProductDemoService(station_registry_path=str(registry), routing_provider=FailingRouter())
    try:
        service.recommend_location("RQ", latitude=21, longitude=105, connector_type=ConnectorType.CCS2, required_energy_kwh=20, max_power_kw=60, energy_deadline_minute=900)
    except ValueError as error:
        assert "road routing failed" in str(error)
    else:
        raise AssertionError("routing failure must be explicit")


def test_location_adapter_uses_requested_connector_count_and_site_cap() -> None:
    station = RegistryStation("s", "S", None, 1, 2, (ConnectorType.CCS2, ConnectorType.CHADEMO), 2, 100, 50, None, None, "x", None)
    state = ProductDemoService._registry_runtime_state(station, ConnectorType.CHADEMO, 614)
    assert state.station.site_power_cap_kw == 50
    assert [charger.id for charger in state.station.chargers] == ["s-1", "s-2"]
    assert all(charger.connector_type is ConnectorType.CHADEMO for charger in state.station.chargers)
    assert state.station.site_power_cap_kw < sum(charger.max_power_kw for charger in state.station.chargers)


def test_stale_or_non_current_location_offer_is_rejected_and_fresh_offer_succeeds(tmp_path: Path) -> None:
    registry = tmp_path / "registry.jsonl"
    registry.write_text('{"station_id":"far","name":"Far","address":null,"latitude":21,"longitude":105,"connector_types":["CCS2"],"charger_count":1,"charger_power_kw":120,"site_power_kw":120,"province_code":null,"commune_name":null,"provenance":"VGreen","config_src":null,"connector_provenance":{"match_confidence":"P036_SIMULATED"}}\n', encoding="utf-8")
    service = ProductDemoService(station_registry_path=str(registry), routing_provider=FakeRouter())
    service._recommender = service._deterministic_recommender
    service.recommend_location("RQ-stale", latitude=21, longitude=105, connector_type=ConnectorType.CCS2, required_energy_kwh=20, max_power_kw=120, energy_deadline_minute=900, candidate_limit=1)
    item = service.requests["RQ-stale"]
    item.working_state = replace(item.working_state, pending_offers=tuple(replace(offer, source_sequence_or_version="stale", evidence_ref=replace(offer.evidence_ref, source_sequence_or_version="stale")) for offer in item.working_state.pending_offers))
    assert service.accept("RQ-stale", "Accept far")["outcome"]["kind"] != "ACTION_PROPOSAL_CREATED"
    service.recommend_location("RQ-fresh", latitude=21, longitude=105, connector_type=ConnectorType.CCS2, required_energy_kwh=20, max_power_kw=120, energy_deadline_minute=900, candidate_limit=1)
    assert service.accept("RQ-fresh", "Accept unknown")["outcome"]["kind"] != "ACTION_PROPOSAL_CREATED"
    assert service.accept("RQ-fresh", "Accept far")["outcome"]["kind"] == "ACTION_PROPOSAL_CREATED"


def test_location_contexts_are_isolated_across_requests(tmp_path: Path) -> None:
    registry = tmp_path / "registry.jsonl"
    _write_two_station_registry(registry)
    service = ProductDemoService(station_registry_path=str(registry), routing_provider=RequestScopedRouter())
    service._recommender = service._deterministic_recommender

    payload_a = _recommend_two_station_location(service, "RQ-A", 21)
    payload_b = _recommend_two_station_location(service, "RQ-B", 22)

    assert set(service._location_contexts) == {"RQ-A", "RQ-B"}
    assert {item.station_id: item.travel_minutes for item in service._location_contexts["RQ-A"].travel_times} == {
        "S1": 1,
        "S2": 60,
    }
    assert {item.station_id: item.travel_minutes for item in service._location_contexts["RQ-B"].travel_times} == {
        "S1": 60,
        "S2": 1,
    }
    assert payload_a["offers"][0]["station_id"] == "S1"
    assert payload_b["offers"][0]["station_id"] == "S2"
    assert service.accept("RQ-A", "Accept S1")["outcome"]["kind"] == "ACTION_PROPOSAL_CREATED"
    assert service.requests["RQ-A"].proposal.exact_verified_allocation.assignments[0].occupancy_start_minute == 615

    _recommend_two_station_location(service, "RQ-A", 21)
    context_a = service._location_contexts["RQ-A"]
    state_a = context_a.owner._states["S1"]
    context_a.owner._states["S1"] = replace(state_a, last_event_sequence=state_a.last_event_sequence + 1)

    assert service.accept("RQ-A", "Accept S1")["outcome"]["kind"] != "ACTION_PROPOSAL_CREATED"
    assert service.accept("RQ-B", "Accept S2")["outcome"]["kind"] == "ACTION_PROPOSAL_CREATED"
    assert service.requests["RQ-B"].proposal.exact_verified_allocation.assignments[0].occupancy_start_minute == 615


def test_reset_clears_location_request_lifecycle_and_restores_legacy_owner(tmp_path: Path) -> None:
    registry = tmp_path / "registry.jsonl"
    _write_two_station_registry(registry)
    service = ProductDemoService(station_registry_path=str(registry), routing_provider=RequestScopedRouter())
    service._recommender = service._deterministic_recommender
    _recommend_two_station_location(service, "RQ-reset", 21)
    assert service.requests["RQ-reset"].working_state.pending_offers

    service.reset()
    state = service.authoritative_state()

    assert service._location_contexts == {}
    assert not hasattr(service, "_location_station_ids")
    assert getattr(service, "_active_origin_id", None) in (None, "origin-campus")
    assert service.requests == {}
    assert all(request.working_state is None or not request.working_state.pending_offers for request in service.requests.values())
    assert all(request.proposal is None for request in service.requests.values())
    assert {runtime.station.id for runtime in state.snapshot.stations} == {"station-a", "station-b", "station-c"}
    assert service._owner.latest_network_state("origin-campus").travel_times


def test_location_recommendation_publishes_pending_offer_through_canonical_workflow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry = tmp_path / "registry.jsonl"
    _write_two_station_registry(registry)
    service = ProductDemoService(station_registry_path=str(registry), routing_provider=RequestScopedRouter())
    service._recommender = service._deterministic_recommender
    canonical_calls = []
    original_recommend = NormalE2EFlow.recommend

    def record_recommend(flow, turn):
        result = original_recommend(flow, turn)
        canonical_calls.append(result)
        return result

    monkeypatch.setattr(NormalE2EFlow, "recommend", record_recommend)
    _recommend_two_station_location(service, "RQ-workflow", 21)

    item = service.requests["RQ-workflow"]
    context = service._location_contexts["RQ-workflow"]
    assert len(canonical_calls) == 1
    assert item.working_state is canonical_calls[0].working_state
    assert item.working_state.pending_offers
    offer = item.working_state.pending_offers[0]
    assert isinstance(offer, PendingOffer)
    assert offer.identity.request_id == "RQ-workflow"
    assert offer.source_sequence_or_version == context.source_version
    assert offer.evidence_ref.evidence_kind is EvidenceKind.VERIFIED_OPTIMIZER
    assert offer.evidence_ref.source_sequence_or_version == context.source_version

    accepted = service.accept("RQ-workflow", "Accept S1")
    assert accepted["outcome"]["kind"] == "ACTION_PROPOSAL_CREATED"
    assert item.proposal is not None
    assert accepted["outcome"]["proposal"]["non_binding"] is True
