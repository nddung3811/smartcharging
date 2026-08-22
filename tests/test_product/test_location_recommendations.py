from pathlib import Path

from src.data_pipeline.routing import RoadRoute, RoutingError
from src.domain.charging import ConnectorType
from src.product.demo import ProductDemoService


class FakeRouter:
    def route_table(self, latitude, longitude, destinations):
        routes = {"near": RoadRoute("near", 0.3, 12, "OSRM_TABLE"), "far": RoadRoute("far", 1.2, 3, "OSRM_TABLE")}
        return tuple(routes[station_id] for station_id, _, _ in destinations)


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
    assert payload["driver_location"] == {"latitude": 21.0, "longitude": 105.0}
    assert captured[0][0].per_station_solve_limit_seconds == 5.0
    assert captured[0][0].policy.value == "EARLIEST_COMPLETION"
    assert {item.station_id: item.travel_minutes for item in captured[0][0].travel_times} == {"near": 12, "far": 3}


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
