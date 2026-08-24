from pathlib import Path
from time import perf_counter

import pytest
from fastapi.testclient import TestClient

import src.api.routes.product_v2 as product_v2_routes
from src.data_pipeline.station_registry import DEFAULT_MVP_STATION_REGISTRY_PATH
from src.product.main import app
from src.product.persistence import DurableRequestService, database_from_url
from src.product.persistence.station_catalog import StationCatalogRepository


def test_import_search_pagination_nearby_and_truthful_status(tmp_path: Path) -> None:
    database = database_from_url(f"sqlite:///{(tmp_path / 'stations.db').as_posix()}", app_env="test")
    database.create_schema_for_test()

    started = perf_counter()
    with database.transaction() as session:
        imported = StationCatalogRepository(session).replace_snapshot(DEFAULT_MVP_STATION_REGISTRY_PATH)
    import_seconds = perf_counter() - started
    assert imported["station_count"] == 5_850
    assert imported["snapshot_version"].startswith("registry-")
    assert import_seconds < 10

    started = perf_counter()
    with database.transaction() as session:
        repository = StationCatalogRepository(session)
        page = repository.list_stations(query="Bà Triệu", connector_type="CCS2", page=1, page_size=10)
        nearby = repository.nearby(latitude=21.0114, longitude=105.850021, connector_type="CCS2", limit=10)
    query_seconds = perf_counter() - started

    assert page.items
    assert page.page_size == 10
    assert page.total >= len(page.items)
    assert all(item["operational_status"] == "TELEMETRY_UNKNOWN" for item in page.items)
    assert all(item["operational_status_label"] == "Chưa có dữ liệu trực tuyến" for item in page.items)
    assert len(nearby) == 10
    assert [item["distance_km"] for item in nearby] == sorted(item["distance_km"] for item in nearby)
    assert query_seconds < 1


def test_station_snapshot_import_is_idempotent(tmp_path: Path) -> None:
    database = database_from_url(f"sqlite:///{(tmp_path / 'idempotent-stations.db').as_posix()}", app_env="test")
    database.create_schema_for_test()
    with database.transaction() as session:
        first = StationCatalogRepository(session).replace_snapshot(DEFAULT_MVP_STATION_REGISTRY_PATH)
    with database.transaction() as session:
        repository = StationCatalogRepository(session)
        second = repository.replace_snapshot(DEFAULT_MVP_STATION_REGISTRY_PATH)
        page = repository.list_stations(page_size=1)
    assert second == first
    assert page.total == 5_850


def test_station_catalog_api_is_paginated_and_never_invents_live_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = database_from_url(f"sqlite:///{(tmp_path / 'station-api.db').as_posix()}", app_env="test")
    database.create_schema_for_test()
    with database.transaction() as session:
        StationCatalogRepository(session).replace_snapshot(DEFAULT_MVP_STATION_REGISTRY_PATH)
    monkeypatch.setattr(product_v2_routes, "durable_request_service", lambda: DurableRequestService(database))
    client = TestClient(app)

    page = client.get("/api/product/v2/stations?q=Bà Triệu&connector_type=CCS2&page_size=5")
    assert page.status_code == 200
    assert page.json()["total"] >= len(page.json()["stations"]) > 0
    assert len(page.json()["stations"]) <= 5
    assert all(item["operational_status"] == "TELEMETRY_UNKNOWN" for item in page.json()["stations"])

    nearby = client.get(
        "/api/product/v2/stations/nearby?latitude=21.0114&longitude=105.850021&connector_type=CCS2&limit=10"
    )
    assert nearby.status_code == 200
    assert len(nearby.json()["stations"]) == 10
    station_id = nearby.json()["stations"][0]["station_id"]
    detail = client.get(f"/api/product/v2/stations/{station_id}")
    assert detail.status_code == 200
    assert detail.json()["station_id"] == station_id
