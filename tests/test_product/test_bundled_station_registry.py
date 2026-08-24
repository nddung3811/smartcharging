import json
from pathlib import Path

import pytest

from src.data_pipeline.geocoding import GeocodedLocation, GeocodingError
from src.data_pipeline.routing import RoadRoute
from src.data_pipeline.station_registry import DEFAULT_MVP_STATION_REGISTRY_PATH, load_registry
from src.domain.charging import ConnectorType
from src.product.demo import DEFAULT_DEVELOPMENT_OSRM_URL, ProductDemoService


class DeterministicTableRouter:
    def __init__(self) -> None:
        self.calls: list[tuple[float, float, tuple[tuple[str, float, float], ...]]] = []

    def route_table(self, latitude, longitude, destinations):
        self.calls.append((latitude, longitude, destinations))
        return tuple(RoadRoute(station_id, 1.0, 1, "OSRM_TABLE") for station_id, _, _ in destinations)


def _write_registry(path: Path, station_id: str) -> None:
    path.write_text(
        json.dumps(
            {
                "station_id": station_id,
                "name": station_id,
                "address": None,
                "latitude": 21.0114,
                "longitude": 105.850021,
                "connector_types": ["CCS2"],
                "charger_count": 1,
                "charger_power_kw": 60,
                "site_power_kw": 60,
                "province_code": "HNO",
                "commune_name": None,
                "provenance": "test",
                "config_src": None,
                "connector_provenance": {"match_confidence": "P036_SIMULATED"},
            }
        )
        + "\n",
        encoding="utf-8",
    )


def test_default_registry_resolution_uses_bundled_snapshot(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("P036_STATION_REGISTRY_PATH", raising=False)

    service = ProductDemoService()

    assert DEFAULT_MVP_STATION_REGISTRY_PATH.is_file()
    assert len(service._station_registry) == 5850


def test_development_uses_public_osrm_only_when_no_explicit_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("P036_OSRM_BASE_URL", raising=False)
    monkeypatch.setenv("APP_ENV", "development")

    service = ProductDemoService()

    assert service._routing_provider._base_url == DEFAULT_DEVELOPMENT_OSRM_URL


def test_production_requires_an_explicit_osrm_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("P036_OSRM_BASE_URL", raising=False)
    monkeypatch.setenv("APP_ENV", "production")

    service = ProductDemoService()

    assert service._routing_provider is None


def test_environment_registry_path_overrides_bundled_snapshot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    override = tmp_path / "environment.jsonl"
    _write_registry(override, "environment-station")
    monkeypatch.setenv("P036_STATION_REGISTRY_PATH", str(override))

    service = ProductDemoService()

    assert [station.station_id for station in service._station_registry] == ["environment-station"]


def test_constructor_registry_path_overrides_environment_and_bundled_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    environment = tmp_path / "environment.jsonl"
    constructor = tmp_path / "constructor.jsonl"
    _write_registry(environment, "environment-station")
    _write_registry(constructor, "constructor-station")
    monkeypatch.setenv("P036_STATION_REGISTRY_PATH", str(environment))

    service = ProductDemoService(station_registry_path=str(constructor))

    assert [station.station_id for station in service._station_registry] == ["constructor-station"]


@pytest.mark.parametrize("override_kind", ["environment", "constructor"])
def test_missing_explicit_registry_path_fails_without_bundled_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, override_kind: str
) -> None:
    missing = tmp_path / "missing.jsonl"
    if override_kind == "environment":
        monkeypatch.setenv("P036_STATION_REGISTRY_PATH", str(missing))
        with pytest.raises(FileNotFoundError):
            ProductDemoService()
    else:
        monkeypatch.setenv("P036_STATION_REGISTRY_PATH", str(DEFAULT_MVP_STATION_REGISTRY_PATH))
        with pytest.raises(FileNotFoundError):
            ProductDemoService(station_registry_path=str(missing))


def test_malformed_explicit_registry_path_preserves_loader_failure(tmp_path: Path) -> None:
    malformed = tmp_path / "malformed.jsonl"
    malformed.write_text("not-json\n", encoding="utf-8")

    with pytest.raises(json.JSONDecodeError):
        ProductDemoService(station_registry_path=str(malformed))


def test_bundled_registry_has_expected_snapshot_sanity() -> None:
    registry = load_registry(DEFAULT_MVP_STATION_REGISTRY_PATH)
    representative = next(station for station in registry if station.station_id == "vn-c-hno0024")

    assert len(registry) == 5850
    assert len({station.station_id for station in registry}) == len(registry)
    assert representative.name
    assert representative.provenance
    assert representative.config_src is not None
    assert representative.connector_provenance is not None
    assert representative.connector_provenance["match_confidence"] == "P036_SIMULATED"


def test_location_discovery_uses_bundled_registry_without_registry_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("P036_STATION_REGISTRY_PATH", raising=False)
    router = DeterministicTableRouter()
    service = ProductDemoService(routing_provider=router)
    service._recommender = service._deterministic_recommender

    result = service.recommend_location(
        "RQ-BUNDLED-REGISTRY",
        latitude=21.0114,
        longitude=105.850021,
        connector_type=ConnectorType.CCS2,
        required_energy_kwh=1,
        max_power_kw=50,
        energy_deadline_minute=900,
        candidate_limit=1,
    )

    assert result["candidate_count"] == 1
    assert result["candidates"][0]["station_id"]
    assert result["candidates"][0]["provenance"]
    assert result["candidates"][0]["routing_source"] == "OSRM_TABLE"
    assert len(router.calls) == 1
    assert len(router.calls[0][2]) == 20


def test_station_location_search_accepts_partial_unaccented_address() -> None:
    service = ProductDemoService()

    result = service.search_station_locations("ba trieu", limit=3)

    assert result["locations"]
    assert len(result["locations"]) <= 3
    assert all("latitude" in item and "longitude" in item for item in result["locations"])


def test_station_location_search_falls_back_to_geocoder_and_caches_result() -> None:
    class Geocoder:
        calls = 0

        def geocode(self, query: str) -> GeocodedLocation:
            self.calls += 1
            return GeocodedLocation(20.986, 105.841, f"{query}, Việt Nam", "TEST_GEOCODER")

    geocoder = Geocoder()
    service = ProductDemoService(geocoding_provider=geocoder)

    first = service.search_station_locations("43 Lương Khánh Thiện, Hà Nội")
    second = service.search_station_locations("43 Lương Khánh Thiện, Hà Nội")

    assert first["source"] == "TEST_GEOCODER"
    assert first["locations"][0]["kind"] == "DRIVER_LOCATION"
    assert first["locations"][0]["latitude"] == 20.986
    assert second == first
    assert geocoder.calls == 1


def test_station_location_search_distinguishes_unavailable_geocoder() -> None:
    class UnavailableGeocoder:
        def geocode(self, query: str) -> GeocodedLocation:
            raise GeocodingError("address provider is unavailable")

    result = ProductDemoService(geocoding_provider=UnavailableGeocoder()).search_station_locations(
        "43 Lương Khánh Thiện, Hà Nội"
    )

    assert result == {
        "query": "43 Lương Khánh Thiện, Hà Nội",
        "locations": [],
        "source": "GEOCODER_UNAVAILABLE",
    }
