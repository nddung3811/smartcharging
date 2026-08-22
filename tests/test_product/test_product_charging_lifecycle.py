from dataclasses import replace
from pathlib import Path

import pytest

from src.data_pipeline.routing import RoadRoute
from src.domain.charging import ConnectorType
from src.network_offers.validation import validate_and_prepare_reroute
from src.product.demo import ProductChargingError, ProductDemoService


class RecordingRouter:
    def __init__(self) -> None:
        self.calls = 0

    def route_table(self, latitude, longitude, destinations):
        del latitude, longitude
        self.calls += 1
        return tuple(RoadRoute(station_id, 1.25, 1, "OSRM_TABLE") for station_id, _, _ in destinations)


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
    assert service.requests["RQ-FAULT"].proposal is None
    assert service.requests["RQ-FAULT"].accepted_station_id is None
    assert service.requests["RQ-FAULT"].status == "NO_VERIFIED_ALTERNATIVE"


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

    def recording(snapshot, request, k):
        snapshots.append({state.station.id for state in snapshot.stations})
        return original(snapshot, request, k)

    service._recommender = recording
    offers = service._offers_from_state(item.working_state)

    assert offers
    assert snapshots
    assert all(station_ids == {"S1"} for station_ids in snapshots)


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
