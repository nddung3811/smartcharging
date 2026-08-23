from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import src.api.routes.product_v2 as product_v2_routes
from src.product.main import app
from src.product.persistence import DurableRequestService, database_from_url
from src.product.session_tokens import AnonymousSessionSigner


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    database = database_from_url(f"sqlite:///{(tmp_path / 'api.db').as_posix()}", app_env="test")
    database.create_schema_for_test()
    service = DurableRequestService(database)
    signer = AnonymousSessionSigner.from_text("test-session-signing-key-with-at-least-32-bytes")
    monkeypatch.setattr(product_v2_routes, "durable_request_service", lambda: service)
    monkeypatch.setattr(product_v2_routes, "anonymous_session_signer", lambda: signer)
    return TestClient(app)


def create_session(client: TestClient) -> tuple[str, dict[str, str]]:
    response = client.post("/api/product/v2/driver/sessions")
    assert response.status_code == 201
    payload = response.json()
    return payload["session_id"], {
        "Authorization": f"Bearer {payload['session_token']}",
        "X-Driver-Session": payload["session_id"],
    }


def test_driver_request_uuid_history_idempotency_and_operator_projection(client: TestClient) -> None:
    session_id, headers = create_session(client)
    first = client.post(
        "/api/product/v2/driver/requests",
        headers={**headers, "Idempotency-Key": "create-request-one"},
        json={"utterance": "Tôi cần sạc trước 21:00"},
    )
    assert first.status_code == 201
    repeated = client.post(
        "/api/product/v2/driver/requests",
        headers={**headers, "Idempotency-Key": "create-request-one"},
        json={"utterance": "Tôi cần sạc trước 21:00"},
    )
    second = client.post(
        "/api/product/v2/driver/requests",
        headers={**headers, "Idempotency-Key": "create-request-two"},
        json={"utterance": "Tôi cần sạc trước 22:00"},
    )

    assert repeated.json()["request_id"] == first.json()["request_id"]
    assert second.json()["request_id"] != first.json()["request_id"]
    assert first.json()["driver_session_id"] == session_id
    history = client.get("/api/product/v2/driver/requests", headers=headers)
    assert [item["request_id"] for item in history.json()["requests"]] == [
        first.json()["request_id"],
        second.json()["request_id"],
    ]
    operator = client.get("/api/product/v2/operator/requests")
    assert len(operator.json()["requests"]) == 2

    selection = client.post(
        f"/api/product/v2/driver/requests/{first.json()['request_id']}/selection",
        headers={**headers, "Idempotency-Key": "select-station-one"},
        json={"station_id": "station-c", "expected_version": 1},
    )
    assert selection.status_code == 200
    assert selection.json()["status"] == "SELECTION_SUBMITTED"
    assert selection.json()["projection"]["selection_intent"] == {"station_id": "station-c"}
    repeated_selection = client.post(
        f"/api/product/v2/driver/requests/{first.json()['request_id']}/selection",
        headers={**headers, "Idempotency-Key": "select-station-one"},
        json={"station_id": "station-c", "expected_version": 1},
    )
    assert repeated_selection.json()["version"] == 2
    stale_selection = client.post(
        f"/api/product/v2/driver/requests/{first.json()['request_id']}/selection",
        headers={**headers, "Idempotency-Key": "select-station-stale"},
        json={"station_id": "station-b", "expected_version": 1},
    )
    assert stale_selection.status_code == 409


def test_driver_cannot_read_another_session_request(client: TestClient) -> None:
    _, first_headers = create_session(client)
    created = client.post(
        "/api/product/v2/driver/requests",
        headers={**first_headers, "Idempotency-Key": "create-private-one"},
        json={"utterance": "Yêu cầu riêng"},
    ).json()
    _, second_headers = create_session(client)
    response = client.get(
        f"/api/product/v2/driver/requests/{created['request_id']}",
        headers=second_headers,
    )
    assert response.status_code == 404


def test_refresh_reads_and_explicit_reset_deletes_only_current_session(client: TestClient) -> None:
    _, first_headers = create_session(client)
    _, second_headers = create_session(client)
    for headers, key in ((first_headers, "create-reset-one"), (second_headers, "create-reset-two")):
        client.post(
            "/api/product/v2/driver/requests",
            headers={**headers, "Idempotency-Key": key},
            json={"utterance": "Cần sạc"},
        )

    first_read = client.get("/api/product/v2/driver/requests", headers=first_headers)
    second_read = client.get("/api/product/v2/driver/requests", headers=first_headers)
    assert second_read.json() == first_read.json()

    reset = client.post(
        "/api/product/v2/driver/demo/reset",
        headers=first_headers,
        json={"confirmation": "RESET_MY_DEMO"},
    )
    assert reset.json() == {"deleted_requests": 1}
    assert client.get("/api/product/v2/driver/requests", headers=first_headers).json()["requests"] == []
    assert len(client.get("/api/product/v2/driver/requests", headers=second_headers).json()["requests"]) == 1


def test_invalid_session_and_idempotency_conflict_are_explicit(client: TestClient) -> None:
    invalid = client.get(
        "/api/product/v2/driver/requests",
        headers={"Authorization": "Bearer invalid"},
    )
    assert invalid.status_code == 401

    _, headers = create_session(client)
    first = client.post(
        "/api/product/v2/driver/requests",
        headers={**headers, "Idempotency-Key": "conflicting-key"},
        json={"utterance": "Yêu cầu một"},
    )
    assert first.status_code == 201
    conflict = client.post(
        "/api/product/v2/driver/requests",
        headers={**headers, "Idempotency-Key": "conflicting-key"},
        json={"utterance": "Yêu cầu khác"},
    )
    assert conflict.status_code == 409
