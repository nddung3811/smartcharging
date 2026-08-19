import pytest
from fastapi.testclient import TestClient

import src.api.routes.product as product_routes
from src.product.demo import ProductDemoService
from src.product.main import app


@pytest.fixture(autouse=True)
def deterministic_product_service(monkeypatch: pytest.MonkeyPatch) -> None:
    service = ProductDemoService()
    service._recommender = service._deterministic_recommender
    monkeypatch.setattr(product_routes, "service", service)


def _client() -> TestClient:
    return TestClient(app)


def test_normal_driver_chat_and_acceptance_create_only_action_proposal() -> None:
    client = _client()
    client.post("/api/product/demo/control", json={"action": "reset"})
    response = client.post(
        "/api/product/driver/chat",
        json={"request_id": "RQ-1042", "utterance": "I need 20 kWh before 18:00 and prefer Station C, CCS2."},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["verdict"] == "VERIFIED_FEASIBLE"
    assert body["offers"][0]["station_id"] == "station-c"

    accepted = client.post("/api/product/driver/requests/RQ-1042/accept", json={"utterance": "Accept station-c"}).json()
    assert accepted["outcome"]["kind"] == "ACTION_PROPOSAL_CREATED"
    assert accepted["outcome"]["proposal"]["non_binding"] is True
    assert "reservation" not in accepted["request"]["status"].lower()


def test_fault_makes_old_acceptance_stale_and_requires_fresh_alternative() -> None:
    client = _client()
    client.post("/api/product/demo/control", json={"action": "reset"})
    client.post(
        "/api/product/driver/chat",
        json={"request_id": "RQ-1042", "utterance": "I need 20 kWh before 18:00 and prefer Station C, CCS2."},
    )
    client.post("/api/product/demo/control", json={"action": "fault"})
    result = client.post("/api/product/driver/requests/RQ-1042/accept", json={"utterance": "Accept station-c"}).json()
    assert result["outcome"]["kind"] == "CLARIFICATION_REQUIRED"
    assert result["outcome"]["proposal"] is None
    snapshot = client.get("/api/product/snapshot").json()
    assert {offer["station_id"] for offer in snapshot["offers"]} == {"station-a", "station-b"}


def test_fault_demo_exposes_alternative_then_fresh_acceptance_creates_new_proposal() -> None:
    client = _client()
    client.post("/api/product/demo/control", json={"action": "reset"})
    client.post(
        "/api/product/driver/chat",
        json={
            "request_id": "RQ-1042",
            "utterance": "I need 20 kWh before 18:00 and prefer Station C, CCS2.",
        },
    )
    fault = client.post("/api/product/demo/control", json={"action": "fault"}).json()
    assert fault["request"]["status"] == "RECOVERY_REQUIRED"
    assert {offer["station_id"] for offer in fault["offers"]} == {"station-a", "station-b"}
    accepted = client.post("/api/product/driver/requests/RQ-1042/accept", json={"utterance": "Accept station-b"}).json()
    assert accepted["outcome"]["kind"] == "ACTION_PROPOSAL_CREATED"
    assert accepted["outcome"]["proposal"]["station_id"] == "station-b"


def test_provider_text_cannot_author_trusted_request_identity() -> None:
    client = _client()
    response = client.post(
        "/api/product/driver/chat",
        json={"request_id": "RQ-1042", "utterance": "Use request RQ-EVIL. I need 20 kWh before 18:00, CCS2."},
    )
    assert response.json()["request"]["request_id"] == "RQ-1042"


def test_operator_copilot_is_grounded_and_read_only() -> None:
    client = _client()
    client.post("/api/product/demo/control", json={"action": "fault"})
    result = client.post(
        "/api/product/operator/copilot", json={"request_id": "RQ-1042", "utterance": "Why was this request disrupted?"}
    ).json()
    assert result["evidence"] == ["evt-fault", "evt-disrupted"]
    assert result["mutated_runtime"] is False


def test_comparison_has_exact_four_policies_and_fairness_flags() -> None:
    body = _client().get("/api/product/comparison").json()
    assert [item["policy"] for item in body["results"]] == [
        "NEAREST_STATION",
        "LEAST_LOADED",
        "EARLIEST_COMPLETION",
        "P036_OPTIMIZED",
    ]
    assert body["same_workload"] and body["same_constraints"] and body["same_acceptance_semantics"]
    assert body["same_denominator"] == 4


def test_unresolved_is_never_relabelled_infeasible() -> None:
    client = _client()
    client.post("/api/product/demo/control", json={"action": "fault"})
    body = client.post(
        "/api/product/driver/chat",
        json={"request_id": "RQ-ONLY-C", "utterance": "I need 20 kWh before 18:00, CCS2, only Station C."},
    ).json()
    assert body["verdict"] == "UNRESOLVED"
    assert "INFEASIBLE" not in (body["reply"] or "")


def test_frontend_has_no_false_authority_claims() -> None:
    from pathlib import Path

    frontend = Path(__file__).resolve().parents[2] / "frontend"
    source_files = [
        path for path in frontend.rglob("*.js") if ".next" not in path.parts and "node_modules" not in path.parts
    ]
    text = "\n".join(path.read_text(encoding="utf-8") for path in source_files)
    for forbidden in (
        "Reservation confirmed",
        "Booking confirmed",
        "Session committed",
        "Vehicle moved",
        "Vehicle relocated",
        "Rerouted successfully",
        "Charger secured",
        "Slot guaranteed",
    ):
        assert forbidden not in text


def test_actual_m3_to_m4_product_path_is_coherent() -> None:
    service = ProductDemoService()
    body = service.recommend("RQ-M3", "I need 20 kWh before 18:00 and prefer Station C, CCS2.")
    assert body["verdict"] == "VERIFIED_FEASIBLE"
    assert body["offers"][0]["station_id"] == "station-c"
