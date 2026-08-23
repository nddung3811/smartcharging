from dataclasses import replace
from pathlib import Path

import pytest

from src.data_pipeline.routing import RoadRoute, RoutingError
from src.domain.charging import ConnectorType
from src.network_offers.validation import validate_and_prepare_reroute
from src.product.demo import ProductChargingError, ProductDemoService
from src.runtime.models import RuntimeObservation
from src.runtime.transitions import RuntimeObserved, apply_message


class RecordingRouter:
    def __init__(self) -> None:
        self.calls = 0

    def route_table(self, latitude, longitude, destinations):
        del latitude, longitude
        self.calls += 1
        return tuple(RoadRoute(station_id, 1.25, 1, "OSRM_TABLE") for station_id, _, _ in destinations)


class FailingRouter:
    def route_table(self, latitude, longitude, destinations):
        del latitude, longitude, destinations
        raise RoutingError("offline")


def _location_service(tmp_path: Path) -> tuple[ProductDemoService, RecordingRouter]:
    registry = tmp_path / "registry.jsonl"
    registry.write_text(
        '{"station_id":"S1","name":"Demo Station","address":"1 Demo Road","latitude":21.0,'
        '"longitude":105.0,"connector_types":["CCS2"],"charger_count":1,"charger_power_kw":60,'
        '"site_power_kw":60,"province_code":"01","commune_name":"Demo","provenance":"VGreen",'
        '"config_src":null,"connector_provenance":{"match_confidence":"P036_SIMULATED"}}\n',
        encoding="utf-8",
    )
    router = RecordingRouter()
    service = ProductDemoService(station_registry_path=str(registry), routing_provider=router)
    service._recommender = service._deterministic_recommender
    return service, router


def _location_proposal(service: ProductDemoService, request_id: str = "RQ-LOCATION") -> tuple[float, object]:
    derived = service.derive_vehicle_request("vinfast-vf5-plus", 20, 80)["canonical_request_input"]
    energy = float(derived["required_energy_kwh"])
    result = service.recommend_location(
        request_id,
        latitude=21.0,
        longitude=105.0,
        connector_type=ConnectorType(str(derived["connector_type"])),
        required_energy_kwh=energy,
        max_power_kw=float(derived["max_charge_power_kw"]),
        energy_deadline_minute=900,
        candidate_limit=1,
    )
    assert result["offers"][0]["status"] == "VERIFIED_FEASIBLE"
    assert result["canonical_request"] == {
        "request_id": request_id,
        "origin_id": "driver-location",
        "connector_type": "CCS2",
        "required_energy_kwh": energy,
        "max_charge_power_kw": 50.0,
        "arrival_minute": 614,
        "energy_deadline_minute": 900,
    }
    accepted = service.accept(request_id, "Accept S1")
    assert accepted["outcome"]["kind"] == "ACTION_PROPOSAL_CREATED"
    assert accepted["outcome"]["proposal"]["non_binding"] is True
    assert accepted["outcome"]["proposal"]["assignments"] == [
        {
            "request_id": request_id,
            "station_id": "S1",
            "charger_id": "S1-1",
            "occupancy_start_minute": 615,
        }
    ]
    assert accepted["outcome"]["proposal"]["charging_slices"]
    assert accepted["outcome"]["proposal"]["evidence_refs"]
    return energy, service._location_contexts[request_id]


def test_final_vehicle_location_charging_happy_path_preserves_runtime_authority(tmp_path: Path) -> None:
    service, router = _location_service(tmp_path)
    energy, context = _location_proposal(service)

    admitted = service.admit_charging("RQ-LOCATION", 614)
    assert service._location_contexts["RQ-LOCATION"] is context
    assert admitted["session"]["remaining_energy_kwh"] == pytest.approx(energy)
    assert admitted["session"]["max_charge_power_kw"] == 50
    assert admitted["current_action_proposal"] is None

    connected = service.connect_charging("RQ-LOCATION", 615, energy)
    assert connected["session"]["phase"] == "CONNECTED_CHARGING"
    reduced = service.observe_charging("RQ-LOCATION", 620, 10.0)
    assert reduced["session"]["remaining_energy_kwh"] == 10.0
    complete = service.observe_charging("RQ-LOCATION", 625, 0.0)
    assert complete["session"]["phase"] == "CONNECTED_COMPLETE"
    assert complete["occupancy_retained"] is True
    departed = service.depart_charging("RQ-LOCATION", 626, 0.0)
    assert departed["session"] is None
    assert departed["occupancy_retained"] is False
    assert departed["termination"]["reason"] == "TARGET_COMPLETED"
    assert context.owner.station_state("S1").sessions == ()
    assert all(not state.sessions for state in service._owner.station_states)
    assert router.calls == 1


def test_fault_handoff_uses_exact_runtime_demand_and_invalidates_old_decision() -> None:
    captured = {}

    def unavailable_reroute(snapshot, request, k):
        del k
        session = next(
            session
            for station in snapshot.stations
            for session in station.sessions
            if session.request_id == request.request_id
        )
        captured.update(
            calls=captured.get("calls", 0) + 1,
            remaining=session.remaining_energy_kwh,
            deadline=session.energy_deadline_minute,
            max_power=session.max_power_kw,
            source_station=request.source_station_id,
            budget=request.per_station_solve_limit_seconds,
        )
        raise RuntimeError("deterministic fixture has no fresh alternative")

    service = ProductDemoService(reroute_recommender=unavailable_reroute)
    service._recommender = service._deterministic_recommender
    service.recommend("RQ-FAULT", "I need 20 kWh before 18:00, CCS2.")
    service.accept("RQ-FAULT", "Accept station-b")
    assert service.requests["RQ-FAULT"].proposal is not None
    service.admit_charging("RQ-FAULT", 614)
    service.connect_charging("RQ-FAULT", 619, 20.0)
    service.observe_charging("RQ-FAULT", 620, 7.0)
    faulted = service.fault_charging("RQ-FAULT", 621, 7.0)

    assert captured == {
        "calls": 1,
        "remaining": 7.0,
        "deadline": 1080,
        "max_power": 60.0,
        "source_station": "station-b",
        "budget": 5.0,
    }
    assert faulted["session"]["phase"] == "BLOCKED_BY_FAULT"
    assert faulted["session"]["service_status"] == "DISRUPTED"
    assert faulted["fault_id"]
    assert service.mode == "fault"
    assert service.requests["RQ-FAULT"].proposal is None
    assert service.requests["RQ-FAULT"].accepted_station_id is None
    assert service.requests["RQ-FAULT"].status == "NO_VERIFIED_ALTERNATIVE"


def test_fault_observation_that_completes_energy_keeps_coherent_complete_occupancy() -> None:
    service = ProductDemoService(reroute_recommender=lambda *_args: (_ for _ in ()).throw(AssertionError()))
    service._recommender = service._deterministic_recommender
    service.recommend("RQ-FAULT-COMPLETE", "I need 20 kWh before 18:00, CCS2.")
    service.accept("RQ-FAULT-COMPLETE", "Accept station-b")
    service.admit_charging("RQ-FAULT-COMPLETE", 614)
    service.connect_charging("RQ-FAULT-COMPLETE", 619, 20)

    faulted = service.fault_charging("RQ-FAULT-COMPLETE", 620, 0)

    assert faulted["session"]["phase"] == "CONNECTED_COMPLETE"
    assert faulted["session"]["service_status"] == "PROTECTED"
    assert faulted["session"]["charger_status"] == "FAULTED"
    assert faulted["workflow_status"] == "CONNECTED_COMPLETE"
    assert faulted["disrupted"] is False
    assert faulted["occupancy_retained"] is True
    assert faulted["fault_id"]
    assert faulted["current_verified_alternatives"] == []


def test_verified_reroute_requires_fresh_acceptance_and_creates_a_new_proposal() -> None:
    holder = {}

    def deterministic_reroute(snapshot, request, k):
        evaluation_request, _ = validate_and_prepare_reroute(snapshot, request)
        return holder["service"]._deterministic_recommender(snapshot, evaluation_request, k)

    service = ProductDemoService(reroute_recommender=deterministic_reroute)
    holder["service"] = service
    service._recommender = service._deterministic_recommender
    service.recommend("RQ-REROUTE", "I need 20 kWh before 18:00, CCS2.")
    first = service.accept("RQ-REROUTE", "Accept station-b")["outcome"]["proposal"]
    service.admit_charging("RQ-REROUTE", 614)
    service.connect_charging("RQ-REROUTE", 619, 20.0)
    service.fault_charging("RQ-REROUTE", 620, 9.0)

    item = service.requests["RQ-REROUTE"]
    assert item.status == "RECOVERY_REQUIRED"
    assert item.proposal is None
    charging = service.charging_state("RQ-REROUTE")
    assert charging["workflow_status"] == "RECOVERY_REQUIRED"
    assert charging["current_verified_alternatives"] == list(item.last_offers)
    selected = item.last_offers[0]["station_id"]
    accepted = service.accept("RQ-REROUTE", f"Accept {selected}")

    assert accepted["outcome"]["kind"] == "ACTION_PROPOSAL_CREATED"
    assert accepted["outcome"]["proposal"]["non_binding"] is True
    assert accepted["outcome"]["proposal"]["proposal_id"] != first["proposal_id"]
    assert item.proposal is not None
    assert item.proposal.source_sequence_or_version != first["source_version"]


def test_stale_action_proposal_admission_is_atomic() -> None:
    service = ProductDemoService()
    service._recommender = service._deterministic_recommender
    service.recommend("RQ-STALE", "I need 20 kWh before 18:00, CCS2.")
    service.accept("RQ-STALE", "Accept station-b")
    before = service._owner.station_state("station-b")
    service._owner._states["station-b"] = replace(before, last_event_sequence=before.last_event_sequence + 1)

    with pytest.raises(ProductChargingError, match="CURRENT_ACTION_PROPOSAL_REQUIRED"):
        service.admit_charging("RQ-STALE", 614)

    assert "RQ-STALE" not in service._charging_demos
    assert service._owner.station_state("station-b").sessions == ()
    assert service.requests["RQ-STALE"].proposal is None


def test_location_recovery_serialization_never_falls_back_to_legacy_owner(tmp_path: Path) -> None:
    service, _ = _location_service(tmp_path)
    derived = service.derive_vehicle_request("vinfast-vf5-plus", 20, 80)["canonical_request_input"]
    service.recommend_location(
        "RQ-LOCATION-STALE",
        latitude=21.0,
        longitude=105.0,
        connector_type=ConnectorType.CCS2,
        required_energy_kwh=float(derived["required_energy_kwh"]),
        max_power_kw=float(derived["max_charge_power_kw"]),
        energy_deadline_minute=900,
        candidate_limit=1,
    )
    item = service.requests["RQ-LOCATION-STALE"]
    assert item.working_state is not None
    snapshots = []
    original = service._deterministic_recommender

    def no_longer_available(snapshot, request, k):
        snapshots.append({state.station.id for state in snapshot.stations})
        result = original(snapshot, request, k)
        return replace(result, offers=())

    service._recommender = no_longer_available
    response = service.accept("RQ-LOCATION-STALE", "Accept S1")

    assert response["outcome"]["kind"] == "PREVIOUS_OFFER_NOT_VERIFIED"
    assert item.last_offers == ()
    assert snapshots == [{"S1"}]


def test_product_adapter_refreshes_from_runtime_authority_before_next_action() -> None:
    service = ProductDemoService()
    service._recommender = service._deterministic_recommender
    service.recommend("RQ-EXTERNAL", "I need 20 kWh before 18:00, CCS2.")
    service.accept("RQ-EXTERNAL", "Accept station-b")
    service.admit_charging("RQ-EXTERNAL", 614)
    service.connect_charging("RQ-EXTERNAL", 619, 20.0)

    owner = service._owner_for_request("RQ-EXTERNAL")
    before = owner.station_state("station-b")
    preparation = owner.prepare_runtime_transition("station-b", 620)
    external = apply_message(
        before,
        RuntimeObserved(
            620,
            before.last_event_sequence + 1,
            RuntimeObservation(620, {"RQ-EXTERNAL": 10.0}),
        ),
    )
    assert external.applied is True
    owner.commit_runtime_transition(external, preparation)

    assert service.charging_state("RQ-EXTERNAL")["session"]["remaining_energy_kwh"] == 10.0
    observed = service.observe_charging("RQ-EXTERNAL", 621, 5.0)
    assert observed["session"]["remaining_energy_kwh"] == 5.0


def test_runtime_transition_invalidates_other_request_offers_and_uses_authoritative_event_minute() -> None:
    service = ProductDemoService()
    service._recommender = service._deterministic_recommender
    service.recommend("RQ-STALE-OTHER", "I need 20 kWh before 18:00, CCS2.")
    service.recommend("RQ-ACTIVE", "I need 20 kWh before 18:00, CCS2.")
    service.accept("RQ-ACTIVE", "Accept station-b")
    service.admit_charging("RQ-ACTIVE", 614)
    service.connect_charging("RQ-ACTIVE", 619, 20.0)

    stale = service.requests["RQ-STALE-OTHER"]
    assert stale.status == "STATE_CHANGED"
    assert stale.last_offers == ()
    assert stale.proposal is None

    service.recommend("RQ-LATE", "I need 10 kWh before 18:00, CCS2.")
    service.accept("RQ-LATE", "Accept station-a")
    event_minutes = {
        event["minute"]
        for event in service.events
        if event.get("request_id") == "RQ-LATE"
        and event["type"] in {"VERIFIED_OPTIONS", "EXPLICIT_ACCEPTANCE", "LATEST_STATE_REVALIDATED"}
    }
    assert event_minutes == {619}


def test_reset_clears_partial_location_charging_lifecycle_and_allows_second_path(tmp_path: Path) -> None:
    service, router = _location_service(tmp_path)
    energy, _ = _location_proposal(service, "RQ-FIRST")
    service.admit_charging("RQ-FIRST", 614)
    service.connect_charging("RQ-FIRST", 615, energy)
    service.observe_charging("RQ-FIRST", 620, 5.0)

    service.reset()

    snapshot = service.snapshot()
    assert snapshot["requests"] == []
    assert snapshot["charging_sessions"] == []
    assert service._location_contexts == {}
    assert service._charging_demos == {}
    assert all(not state.sessions for state in service._owner.station_states)
    assert all(charger.status.value == "AVAILABLE" for state in service._owner.station_states for charger in state.station.chargers)

    _location_proposal(service, "RQ-SECOND")
    assert service.requests["RQ-SECOND"].proposal is not None
    assert router.calls == 2


def test_copilot_explanation_is_fully_read_only(tmp_path: Path) -> None:
    service, _ = _location_service(tmp_path)
    _location_proposal(service, "RQ-COPILOT-READ")
    before = service.snapshot()

    result = service.copilot("RQ-COPILOT-READ", "show latest alternatives")

    assert result["mutated_runtime"] is False
    assert result["evidence"]
    assert service.snapshot() == before


def test_new_chat_recommendation_drops_prior_location_owner(tmp_path: Path) -> None:
    service, _ = _location_service(tmp_path)
    _location_proposal(service, "RQ-REUSED")

    result = service.recommend("RQ-REUSED", "I need 20 kWh before 18:00, CCS2.")

    assert "RQ-REUSED" not in service._location_contexts
    assert {offer["station_id"] for offer in result["offers"]} <= {
        "station-a",
        "station-b",
        "station-c",
    }
    accepted = service.accept("RQ-REUSED", f"Accept {result['offers'][0]['station_id']}")
    assert accepted["outcome"]["kind"] == "ACTION_PROPOSAL_CREATED"


def test_failed_location_retry_does_not_leave_old_decision_current(tmp_path: Path) -> None:
    service, _ = _location_service(tmp_path)
    _location_proposal(service, "RQ-ROUTE-RETRY")
    service._routing_provider = FailingRouter()

    with pytest.raises(ValueError, match="road routing failed"):
        service.recommend_location(
            "RQ-ROUTE-RETRY",
            latitude=21.0,
            longitude=105.0,
            connector_type=ConnectorType.CCS2,
            required_energy_kwh=5.0,
            max_power_kw=60.0,
            energy_deadline_minute=900,
            candidate_limit=1,
        )

    assert "RQ-ROUTE-RETRY" not in service.requests
    assert "RQ-ROUTE-RETRY" not in service._location_contexts
