import pytest
from fastapi.testclient import TestClient

import src.api.routes.product as product_routes
from src.product.demo import ProductDemoService
from src.product.main import app


@pytest.fixture(autouse=True)
def deterministic_service(monkeypatch: pytest.MonkeyPatch) -> None:
    service = ProductDemoService()
    service._recommender = service._deterministic_recommender
    monkeypatch.setattr(product_routes, "service", service)


def test_vehicle_api_lists_and_resolves_deterministically() -> None:
    client = TestClient(app)
    response = client.get("/api/product/vehicles")
    assert response.status_code == 200
    body = response.json()
    assert body["dataset_version"] == "p036-demo-v1"
    assert [item["vehicle_id"] for item in body["vehicles"]] == sorted(
        item["vehicle_id"] for item in body["vehicles"]
    )
    vehicle = client.get("/api/product/vehicles/vinfast-vf6-plus").json()
    assert (vehicle["manufacturer"], vehicle["model"], vehicle["variant"]) == ("VinFast", "VF 6", "Plus")
    assert client.get("/api/product/vehicles/missing").status_code == 404


def test_vehicle_soc_api_derives_location_recommendation_compatible_fields() -> None:
    client = TestClient(app)
    response = client.post(
        "/api/product/vehicles/derive-request",
        json={"vehicle_id": "vinfast-vf5-plus", "current_soc_percent": 20, "target_soc_percent": 80},
    )
    assert response.status_code == 200
    canonical = response.json()["canonical_request_input"]
    assert canonical["required_energy_kwh"] == pytest.approx(22.338)
    assert canonical["max_charge_power_kw"] == 50
    assert canonical["connector_type"] == "CCS2"
    assert {"connector_type", "required_energy_kwh", "max_charge_power_kw"}.issubset(canonical)


@pytest.mark.parametrize(
    "payload",
    [
        {"vehicle_id": "missing", "current_soc_percent": 20, "target_soc_percent": 80},
        {"vehicle_id": "vinfast-vf5-plus", "current_soc_percent": 80, "target_soc_percent": 20},
        {"vehicle_id": "vinfast-vf5-plus", "current_soc_percent": 20, "target_soc_percent": 20},
    ],
)
def test_vehicle_derivation_api_rejects_unknown_or_invalid_input(payload: dict) -> None:
    assert TestClient(app).post("/api/product/vehicles/derive-request", json=payload).status_code == 422
