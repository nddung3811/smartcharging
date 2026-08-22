from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

import src.api.routes.product as product_routes
from src.product.demo import ProductDemoService
from src.product.main import app


def _no_reroute(*args, **kwargs):
    del args, kwargs
    raise RuntimeError("deterministic API fixture has no reroute alternative")


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    service = ProductDemoService(reroute_recommender=_no_reroute)
    service._recommender = service._deterministic_recommender
    monkeypatch.setattr(product_routes, "service", service)
    return TestClient(app)


def _proposal(client: TestClient, request_id: str = "RQ-API") -> dict:
    recommendation = client.post(
        "/api/product/driver/chat",
        json={"request_id": request_id, "utterance": "I need 20 kWh before 18:00, CCS2."},
    )
    assert recommendation.status_code == 200
    accepted = client.post(
        f"/api/product/driver/requests/{request_id}/accept",
        json={"utterance": "Accept station-b"},
    )
    assert accepted.status_code == 200
    proposal = accepted.json()["outcome"]["proposal"]
    assert accepted.json()["outcome"]["kind"] == "ACTION_PROPOSAL_CREATED"
    assert proposal["assignments"][0]["charger_id"] == "B-01"
    assert proposal["charging_slices"]
    assert proposal["evidence_refs"]
    return proposal


def test_api_exposes_admit_connect_observe_complete_depart_and_shared_operator_read(client: TestClient) -> None:
    _proposal(client)
    admitted = client.post("/api/product/driver/requests/RQ-API/charging/admit", json={"occurred_minute": 614})
    assert admitted.status_code == 200
    assert admitted.json()["session"]["phase"] == "WAITING"
    connected = client.post(
        "/api/product/driver/requests/RQ-API/charging/connect",
        json={"occurred_minute": 619, "remaining_energy_kwh": 20},
    )
    assert connected.status_code == 200
    assert connected.json()["session"]["phase"] == "CONNECTED_CHARGING"
    driver = client.get("/api/product/driver/requests/RQ-API/charging")
    operator = client.get("/api/product/operator/requests/RQ-API/charging")
    assert driver.status_code == operator.status_code == 200
    assert operator.json() == driver.json()
    reduced = client.post(
        "/api/product/driver/requests/RQ-API/charging/observation",
        json={"occurred_minute": 620, "remaining_energy_kwh": 5},
    ).json()
    assert reduced["session"]["remaining_energy_kwh"] == 5
    complete = client.post(
        "/api/product/driver/requests/RQ-API/charging/observation",
        json={"occurred_minute": 625, "remaining_energy_kwh": 0},
    ).json()
    assert complete["session"]["phase"] == "CONNECTED_COMPLETE"
    assert complete["occupancy_retained"] is True
    departed = client.post(
        "/api/product/driver/requests/RQ-API/charging/depart",
        json={"occurred_minute": 626, "remaining_energy_kwh": 0},
    ).json()
    assert departed["session"] is None
    assert departed["occupancy_retained"] is False


def test_api_fault_exposes_disrupted_authoritative_state_and_no_current_old_proposal(client: TestClient) -> None:
    _proposal(client, "RQ-FAULT-API")
    client.post("/api/product/driver/requests/RQ-FAULT-API/charging/admit", json={"occurred_minute": 614})
    client.post(
        "/api/product/driver/requests/RQ-FAULT-API/charging/connect",
        json={"occurred_minute": 619, "remaining_energy_kwh": 20},
    )
    response = client.post(
        "/api/product/driver/requests/RQ-FAULT-API/charging/fault",
        json={"occurred_minute": 620, "remaining_energy_kwh": 9},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["session"]["phase"] == "BLOCKED_BY_FAULT"
    assert body["session"]["service_status"] == "DISRUPTED"
    assert body["session"]["remaining_energy_kwh"] == 9
    assert body["workflow_status"] == "NO_VERIFIED_ALTERNATIVE"
    assert body["current_verified_alternatives"] == []
    assert body["current_action_proposal"] is None
    assert body["fault_id"]
    reset = client.post("/api/product/demo/control", json={"action": "reset"})
    assert reset.status_code == 200
    assert reset.json()["charging_sessions"] == []
    assert reset.json()["requests"] == []
    assert client.get("/api/product/driver/requests/RQ-FAULT-API/charging").status_code == 404


def test_api_rejects_invalid_transitions_energy_and_stale_minutes_atomically(client: TestClient) -> None:
    _proposal(client, "RQ-INVALID")
    assert client.post(
        "/api/product/driver/requests/RQ-INVALID/charging/connect",
        json={"occurred_minute": 614, "remaining_energy_kwh": 20},
    ).status_code == 409
    client.post("/api/product/driver/requests/RQ-INVALID/charging/admit", json={"occurred_minute": 614})
    client.post(
        "/api/product/driver/requests/RQ-INVALID/charging/connect",
        json={"occurred_minute": 619, "remaining_energy_kwh": 20},
    )
    before = client.get("/api/product/driver/requests/RQ-INVALID/charging").json()
    assert client.post(
        "/api/product/driver/requests/RQ-INVALID/charging/observation",
        json={"occurred_minute": 618, "remaining_energy_kwh": 10},
    ).status_code == 409
    assert client.post(
        "/api/product/driver/requests/RQ-INVALID/charging/observation",
        json={"occurred_minute": 620, "remaining_energy_kwh": -1},
    ).status_code == 422
    malformed = client.post(
        "/api/product/driver/requests/RQ-INVALID/charging/observation",
        content='{"occurred_minute":620,"remaining_energy_kwh":NaN}',
        headers={"content-type": "application/json"},
    )
    assert malformed.status_code == 422
    assert client.get("/api/product/driver/requests/RQ-INVALID/charging").json() == before


def test_api_rejects_stale_proposal_and_reset_clears_all_charging_state(client: TestClient) -> None:
    _proposal(client, "RQ-STALE-API")
    service = product_routes.service
    state = service._owner._states["station-b"]
    service._owner._states["station-b"] = replace(state, last_event_sequence=state.last_event_sequence + 1)
    rejected = client.post(
        "/api/product/driver/requests/RQ-STALE-API/charging/admit",
        json={"occurred_minute": 614},
    )
    assert rejected.status_code == 409
    assert client.get("/api/product/driver/requests/RQ-STALE-API/charging").status_code == 404

    reset = client.post("/api/product/demo/control", json={"action": "reset"})
    assert reset.status_code == 200
    assert reset.json()["requests"] == []
    assert reset.json()["charging_sessions"] == []
    _proposal(client, "RQ-SECOND-API")
    assert client.post(
        "/api/product/driver/requests/RQ-SECOND-API/charging/admit",
        json={"occurred_minute": 614},
    ).status_code == 200


def test_legacy_fault_control_cannot_replace_active_request_scoped_runtime(client: TestClient) -> None:
    _proposal(client, "RQ-CONTROL")
    client.post(
        "/api/product/driver/requests/RQ-CONTROL/charging/admit",
        json={"occurred_minute": 614},
    )
    before = client.get("/api/product/driver/requests/RQ-CONTROL/charging").json()

    response = client.post("/api/product/demo/control", json={"action": "fault"})

    assert response.status_code == 409
    assert response.json()["detail"] == "REQUEST_SCOPED_CHARGING_FAULT_REQUIRED"
    assert client.get("/api/product/driver/requests/RQ-CONTROL/charging").json() == before


@pytest.mark.parametrize(
    ("path", "payload"),
    [
        (
            "/api/product/vehicles/derive-request",
            {
                "vehicle_id": "vinfast-vf5-plus",
                "current_soc_percent": True,
                "target_soc_percent": 80,
                "charging_mode": "DC",
            },
        ),
        (
            "/api/product/driver/location-recommendations",
            {
                "request_id": "RQ-BOOL-LOCATION",
                "latitude": True,
                "longitude": 105,
                "connector_type": "CCS2",
                "required_energy_kwh": 10,
                "max_power_kw": 60,
                "energy_deadline_minute": 900,
            },
        ),
    ],
)
def test_api_rejects_boolean_values_for_numeric_inputs(
    client: TestClient, path: str, payload: dict
) -> None:
    assert client.post(path, json=payload).status_code == 422


def test_charging_api_rejects_boolean_minute_and_energy(client: TestClient) -> None:
    _proposal(client, "RQ-BOOL-CHARGING")
    assert client.post(
        "/api/product/driver/requests/RQ-BOOL-CHARGING/charging/admit",
        json={"occurred_minute": True},
    ).status_code == 422
    client.post(
        "/api/product/driver/requests/RQ-BOOL-CHARGING/charging/admit",
        json={"occurred_minute": 614},
    )
    assert client.post(
        "/api/product/driver/requests/RQ-BOOL-CHARGING/charging/connect",
        json={"occurred_minute": 619, "remaining_energy_kwh": True},
    ).status_code == 422


def test_admitted_request_identity_cannot_be_reused_for_a_new_recommendation(client: TestClient) -> None:
    _proposal(client, "RQ-REUSE")
    client.post(
        "/api/product/driver/requests/RQ-REUSE/charging/admit",
        json={"occurred_minute": 614},
    )
    before = client.get("/api/product/driver/requests/RQ-REUSE/charging").json()

    response = client.post(
        "/api/product/driver/chat",
        json={"request_id": "RQ-REUSE", "utterance": "I need 5 kWh before 18:00, CCS2."},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "CHARGING_REQUEST_ALREADY_ADMITTED"
    assert client.get("/api/product/driver/requests/RQ-REUSE/charging").json() == before
